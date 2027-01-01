import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

APP_DIR = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
           else os.path.dirname(os.path.abspath(__file__)))
ADB = os.path.join(APP_DIR, "adb.exe")
GNIREHTET = os.path.join(APP_DIR, "gnirehtet-core.exe")
APK = os.path.join(APP_DIR, "gnirehtet.apk")
ENV = dict(os.environ, ADB=ADB, GNIREHTET_APK=APK)
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

PACKAGE = "com.genymobile.gnirehtet"
EXPECTED_VERSION_NAME = "2.5.1"
EXPECTED_VERSION_CODE = 9   # must match REQUIRED_APK_VERSION_CODE in relay-rust/src/main.rs

messages = queue.Queue()
relay = None
busy = False
device_cache = {}      # serial -> {"props": {...}, "helper": {...} or None}
fetching = set()
current = {"kind": "none", "serial": None}

def run(args, timeout=120):
    return subprocess.run(args, env=ENV, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          creationflags=FLAGS, timeout=timeout)

def log(text):
    messages.put(text)

def parse_devices():
    """Return a list of dicts for every line `adb devices -l` reports, or None if adb is missing."""
    try:
        out = run([ADB, "devices", "-l"], timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    devices = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        d = {"serial": parts[0], "state": parts[1], "model": "", "product": ""}
        for p in parts[2:]:
            if ":" in p:
                key, value = p.split(":", 1)
                if key in d:
                    d[key] = value.replace("_", " ")
        devices.append(d)
    return devices

def scan():
    devices = parse_devices()
    if devices is None:
        return "no_adb", None, []
    ready = [d for d in devices if d["state"] == "device"]
    if len(devices) > 1 and len(ready) != 1:
        return "multiple", None, devices
    if ready:
        return "ready", ready[0]["serial"], devices
    if devices:
        return devices[0]["state"], devices[0]["serial"], devices
    return "none", None, []

def device_props(serial):
    out = run([ADB, "-s", serial, "shell", "getprop"], timeout=20).stdout
    props = {m.group(1): m.group(2) for m in re.finditer(r"^\[(.+?)\]: \[(.*?)\]$", out, re.M)}
    return {
        "manufacturer": props.get("ro.product.manufacturer", "").strip(),
        "model": props.get("ro.product.model", "").strip(),
        "brand": props.get("ro.product.brand", "").strip(),
        "android": props.get("ro.build.version.release", "").strip(),
        "sdk": props.get("ro.build.version.sdk", "").strip(),
    }

def helper_info(serial):
    listing = run([ADB, "-s", serial, "shell", "pm", "list", "packages"], timeout=20).stdout
    if f"package:{PACKAGE}" not in [l.strip() for l in listing.splitlines()]:
        return None
    dump = run([ADB, "-s", serial, "shell", "dumpsys", "package", PACKAGE], timeout=20).stdout
    vn = re.search(r"versionName=(\S+)", dump)
    vc = re.search(r"versionCode=(\d+)", dump)
    return {
        "versionName": vn.group(1) if vn else "unknown",
        "versionCode": int(vc.group(1)) if vc else -1,
    }

def fetch_info(serial):
    def worker():
        try:
            device_cache[serial] = {"props": device_props(serial), "helper": helper_info(serial)}
        finally:
            fetching.discard(serial)
    fetching.add(serial)
    threading.Thread(target=worker, daemon=True).start()

def apk_size_text():
    try:
        size = os.path.getsize(APK)
    except OSError:
        return "size unknown"
    return f"{size / (1024 * 1024):.2f} MB ({size:,} bytes)"

def install_helper(serial):
    log(f"Installing the helper app ({apk_size_text()}). If the phone asks, tap Install.")
    r = run([ADB, "-s", serial, "install", "-r", APK], timeout=240)
    output = (r.stdout + r.stderr).strip()
    device_cache.pop(serial, None)
    if r.returncode == 0 and "Success" in output:
        log("Helper app installed.")
        return True
    if "INSTALL_FAILED_USER_RESTRICTED" in output:
        log("The phone blocked the install. Turn on 'Install via USB' in Developer options "
            "(Xiaomi, Redmi, POCO: also turn on 'USB debugging (Security settings)'), then click Install again.")
    elif "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in output or "INSTALL_FAILED_VERSION_DOWNGRADE" in output:
        log("An older helper signed differently is on the phone. Click 'Uninstall helper', then Install.")
    else:
        log("Install failed. If the phone showed a security warning, tap 'Install anyway' and try again.\n" + output)
    return False

def uninstall_helper(serial):
    log("Removing the helper app from the phone...")
    r = run([ADB, "-s", serial, "uninstall", PACKAGE], timeout=60)
    device_cache.pop(serial, None)
    if "Success" in r.stdout:
        log("Helper app removed.")
    else:
        log("Uninstall failed:\n" + (r.stdout + r.stderr).strip())

def start_relay(serial):
    global relay
    relay = subprocess.Popen([GNIREHTET, "run", serial], env=ENV, creationflags=FLAGS,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace")
    threading.Thread(target=pump_output, args=(relay,), daemon=True).start()
    log("Starting. On the phone, tap OK when asked to set up a VPN connection.")

def pump_output(proc):
    for raw in proc.stdout:
        line = raw.strip()
        if not line:
            continue
        log(line)
        m = CONN_RE.match(line)
        if m:
            conn_queue.put((m.group(1), m.group(2).upper(), m.group(3), m.group(4), m.group(5)))

def stop_relay(serial):
    global relay
    if relay and relay.poll() is None:
        relay.terminate()
        try:
            relay.wait(timeout=5)
        except subprocess.TimeoutExpired:
            relay.kill()
    relay = None
    if serial:
        run([GNIREHTET, "stop", serial], timeout=30)
    log("Internet sharing stopped.")

def relay_running():
    return relay is not None and relay.poll() is None

def background(fn, *args):
    global busy
    def target():
        global busy
        try:
            fn(*args)
        except Exception as e:
            log(f"Unexpected error: {e}")
        finally:
            busy = False
    busy = True
    threading.Thread(target=target, daemon=True).start()

def helper_for(serial):
    info = device_cache.get(serial)
    return info["helper"] if info else None

def on_install():
    serial = current["serial"]
    if not serial:
        return
    helper = helper_for(serial)
    if helper and helper["versionCode"] != EXPECTED_VERSION_CODE:
        if not messagebox.askyesno(
                "Replace old helper",
                f"An older helper ({helper['versionName']}, code {helper['versionCode']}) is on this phone.\n\n"
                f"Remove it and install version {EXPECTED_VERSION_NAME} ({apk_size_text()})?"):
            return
        background(lambda: uninstall_helper(serial) or install_helper(serial))
    else:
        if not messagebox.askyesno(
                "Install helper app",
                f"Install the Gnirehtet helper app ({apk_size_text()}) on this phone?\n\n"
                "It will appear in the app drawer as 'Gnirehtet'."):
            return
        background(install_helper, serial)

def on_uninstall():
    serial = current["serial"]
    helper = helper_for(serial)
    if not serial or not helper:
        return
    props = device_cache[serial]["props"]
    name = f"{props['manufacturer']} {props['model']}".strip() or serial
    if messagebox.askyesno(
            "Remove helper app",
            f"Remove the Gnirehtet helper (version {helper['versionName']}) from {name}?\n\n"
            "Your other apps are not affected."):
        background(uninstall_helper, serial)

def on_start():
    serial = current["serial"]
    if not serial or relay_running():
        return

    def job():
        # Reinstalling the app clears its VPN permission, so only install when needed.
        helper = helper_info(serial)
        if helper is None or helper["versionCode"] != EXPECTED_VERSION_CODE:
            if not install_helper(serial):
                return
        device_cache.pop(serial, None)
        start_relay(serial)

    background(job)

def on_stop():
    background(stop_relay, current["serial"])

def on_refresh():
    if current["serial"]:
        device_cache.pop(current["serial"], None)

def on_close():
    if relay_running():
        stop_relay(current["serial"])
    root.destroy()

MAX_LOG_LINES = 200
MAX_CONN_ROWS = 200
CONN_RE = re.compile(r"^\S+ (\S+) INFO (Tcp|Udp)Connection: (\S+) -> (\S+) (Open|Close)$")
conn_queue = queue.Queue()
conn_seq = [0]

def append_log(text):
    log_box.config(state="normal")
    log_box.insert("end", text + "\n")
    total = int(log_box.index("end-1c").split(".")[0])
    if total > MAX_LOG_LINES:
        log_box.delete("1.0", f"{total - MAX_LOG_LINES + 1}.0")
    log_box.see("end")
    log_box.config(state="disabled")

def pump_messages():
    while True:
        try:
            append_log(messages.get_nowait())
        except queue.Empty:
            break
    root.after(150, pump_messages)

STATUS = {
    "ready": ("Connected and authorized", "green"),
    "unauthorized": ("Unauthorized: accept the prompt on the phone", "orange"),
    "offline": ("Offline: old or stale connection, replug the cable", "orange"),
    "multiple": ("More than one device: unplug the extras", "red"),
    "none": ("No phone detected", "red"),
    "no_adb": ("adb.exe is missing. Reinstall Gnirehtet.", "red"),
}

def pump_connections():
    while True:
        try:
            row = conn_queue.get_nowait()
        except queue.Empty:
            break
        children = conn_tree.get_children()
        conn_seq[0] += 1
        conn_tree.insert("", "end", values=(conn_seq[0],) + row)
        if len(children) + 1 > MAX_CONN_ROWS:
            conn_tree.delete(children[0])
        conn_tree.yview_moveto(1.0)
    root.after(150, pump_connections)

def refresh():
    global relay
    if relay is not None and relay.poll() is not None:
        relay = None
        log("Internet sharing ended. Click Start to turn it on again.")

    kind, serial, devices = scan()
    current["kind"], current["serial"] = kind, serial

    # Forget cached details for devices that are no longer listed
    listed = {d["serial"] for d in devices}
    for s in list(device_cache):
        if s not in listed:
            device_cache.pop(s, None)

    devices_box.config(state="normal")
    devices_box.delete("1.0", "end")
    if devices:
        for d in devices:
            devices_box.insert("end", f"{d['serial']}   {d['state']}   {d['model'] or '-'}\n")
    else:
        devices_box.insert("end", "No devices listed by adb.\n")
    devices_box.config(state="disabled")

    info = device_cache.get(serial) if serial else None
    if kind == "ready" and info is None and serial not in fetching and not busy:
        fetch_info(serial)

    text, color = STATUS.get(kind, (f"Phone state: {kind}", "gray"))
    if relay_running():
        text, color = "Internet sharing is ON", "green"
    status.config(text=text, fg=color)

    if info:
        p, h = info["props"], info["helper"]
        phone_name = f"{p['manufacturer']} {p['model']}".strip() or "(name unavailable)"
        detail_phone.set(f"Phone: {phone_name}\nSerial: {serial}\n"
                         f"Android {p['android']} (API {p['sdk']})")
        if h:
            ok = h["versionCode"] == EXPECTED_VERSION_CODE
            detail_helper.set(f"Helper app: {PACKAGE}\nInstalled version: {h['versionName']} "
                              f"(code {h['versionCode']})\nThis GUI expects: {EXPECTED_VERSION_NAME} "
                              f"(code {EXPECTED_VERSION_CODE})"
                              + ("" if ok else "\nOld version: use Install to replace it."))
        else:
            detail_helper.set(f"Helper app: not installed\nThis GUI installs version {EXPECTED_VERSION_NAME}.")
    elif kind == "ready":
        detail_phone.set(f"Phone serial: {serial}\nReading phone details...")
        detail_helper.set("Helper app: checking...")
    else:
        detail_phone.set("No authorized phone selected.")
        detail_helper.set("Helper app: unknown until a phone is connected and authorized.")

    ready = kind == "ready" and not busy
    helper_present = bool(info and info["helper"])
    install_btn.config(state="normal" if ready else "disabled")
    uninstall_btn.config(state="normal" if ready and helper_present else "disabled")
    start_btn.config(state="normal" if ready and not relay_running() else "disabled")
    root.after(2000, refresh)

root = tk.Tk()
root.title("Gnirehtet - Internet sharing for Android")
root.geometry("900x820")
root.minsize(780, 640)
root.resizable(True, True)
root.protocol("WM_DELETE_WINDOW", on_close)

tk.Label(root, text="Gnirehtet", font=("Segoe UI", 16, "bold"), height=1).pack(pady=(8, 2))

# Top: left column (status and details), right column (devices and buttons)
top = tk.Frame(root)
top.pack(fill="x", padx=16)
left = tk.Frame(top)
left.pack(side="left", fill="both", expand=True, anchor="n")
right = tk.Frame(top)
right.pack(side="right", fill="both", expand=True, anchor="n")

status = tk.Label(left, text="Checking...", font=("Segoe UI", 12, "bold"), fg="gray",
                  height=1, width=44, anchor="w")
status.pack(anchor="w", pady=(2, 6))

detail_phone = tk.StringVar(value="")
detail_helper = tk.StringVar(value="")
tk.Label(left, textvariable=detail_phone, font=("Segoe UI", 10), justify="left",
         anchor="w", height=3, width=44).pack(anchor="w")
tk.Label(left, textvariable=detail_helper, font=("Segoe UI", 10), justify="left",
         anchor="w", height=4, width=44).pack(anchor="w", pady=(6, 0))

tk.Label(right, text="All devices adb can see (serial, state, model):",
         font=("Segoe UI", 9, "bold"), anchor="w", height=1, width=44).pack(anchor="w", pady=(2, 0))
devices_box = scrolledtext.ScrolledText(right, height=5, width=44, font=("Consolas", 9), state="disabled")
devices_box.pack(anchor="w")

buttons = tk.Frame(right)
buttons.pack(anchor="w", pady=(8, 0))
install_btn = tk.Button(buttons, text="1. Install helper", width=18, command=on_install, state="disabled")
uninstall_btn = tk.Button(buttons, text="Uninstall helper", width=18, command=on_uninstall, state="disabled")
start_btn = tk.Button(buttons, text="2. Start", width=18, command=on_start, state="disabled")
stop_btn = tk.Button(buttons, text="Stop", width=18, command=on_stop)
refresh_btn = tk.Button(buttons, text="Refresh details", width=18, command=on_refresh)
install_btn.grid(row=0, column=0, padx=3, pady=3)
uninstall_btn.grid(row=0, column=1, padx=3, pady=3)
start_btn.grid(row=1, column=0, padx=3, pady=3)
stop_btn.grid(row=1, column=1, padx=3, pady=3)
refresh_btn.grid(row=2, column=0, padx=3, pady=3)

# Bottom: connections table and raw log in a pane with a draggable divider
paned = tk.PanedWindow(root, orient="vertical", sashrelief="raised", sashwidth=6)
paned.pack(fill="both", expand=True, padx=16, pady=(10, 12))

conn_pane = tk.Frame(paned)
tk.Label(conn_pane, text="Connections through the phone (TCP and UDP):", font=("Segoe UI", 9, "bold"),
         anchor="w", height=1).pack(fill="x")
conn_frame = tk.Frame(conn_pane)
conn_frame.pack(fill="both", expand=True)
conn_tree = ttk.Treeview(conn_frame, columns=("no", "time", "proto", "src", "dst", "event"),
                         show="headings", height=6)
for col, width, title in [("no", 50, "#"), ("time", 110, "Time"), ("proto", 70, "Protocol"),
                          ("src", 190, "From phone"), ("dst", 230, "To internet"),
                          ("event", 70, "State")]:
    conn_tree.heading(col, text=title, anchor="w")
    conn_tree.column(col, width=width, anchor="w", stretch=True)
conn_scroll = ttk.Scrollbar(conn_frame, orient="vertical", command=conn_tree.yview)
conn_tree.configure(yscrollcommand=conn_scroll.set)
conn_tree.pack(side="left", fill="both", expand=True)
conn_scroll.pack(side="right", fill="y")
tk.Label(conn_pane, text="Not shown by the relay: ping (ICMP), HTTP methods and URLs, and the contents "
                         "of HTTPS traffic.", font=("Segoe UI", 8), fg="gray", anchor="w",
         justify="left", wraplength=700).pack(fill="x")

log_pane = tk.Frame(paned)
tk.Label(log_pane, text="Raw relay log (last 200 lines, newest at bottom):",
         font=("Segoe UI", 9, "bold"), anchor="w", height=1).pack(fill="x")
log_box = scrolledtext.ScrolledText(log_pane, height=4, width=76, font=("Consolas", 9), state="disabled")
log_box.pack(fill="both", expand=True)

paned.add(conn_pane, minsize=120, stretch="always")
paned.add(log_pane, minsize=70, stretch="always")

log("Connect your phone and follow the steps shown above.")
pump_messages()
pump_connections()
refresh()
root.mainloop()
