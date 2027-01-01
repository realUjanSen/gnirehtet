import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import scrolledtext

APP_DIR = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
           else os.path.dirname(os.path.abspath(__file__)))
ADB = os.path.join(APP_DIR, "adb.exe")
GNIREHTET = os.path.join(APP_DIR, "gnirehtet-core.exe")
APK = os.path.join(APP_DIR, "gnirehtet.apk")
ENV = dict(os.environ, ADB=ADB, GNIREHTET_APK=APK)
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

messages = queue.Queue()
relay = None
busy = False
current = {"state": None, "serial": None}

GUIDE = {
    "no_adb": "adb.exe is missing from the install folder. Reinstall Gnirehtet.",
    "none": ("No phone detected.\n"
             "1. Connect the phone with a USB cable that carries data (not a charge-only cable).\n"
             "2. On the phone, open Settings > About phone and tap 'Build number' 7 times.\n"
             "3. Go to Settings > System > Developer options and turn on 'USB debugging'.\n"
             "   (On some phones Developer options is under Settings > Additional settings.)\n"
             "4. If the phone asks what the USB connection is for, choose 'File transfer'."),
    "unauthorized": ("The phone has not accepted this computer yet.\n"
                     "Look at the phone screen for 'Allow USB debugging?' with a key fingerprint.\n"
                     "Tick 'Always allow from this computer' and tap Allow.\n"
                     "No popup? Unplug and replug the cable and keep the phone unlocked.\n"
                     "Still nothing? In Developer options tap 'Revoke USB debugging authorizations', then replug."),
    "offline": ("The phone is connected but not responding.\n"
                "Unplug and replug the cable, keep the phone unlocked, and tap Allow if the popup appears.\n"
                "If that fails, turn 'USB debugging' off and on in Developer options."),
    "multiple": "More than one Android device is connected. Unplug the others and keep only this phone.",
    "ready": "Phone connected and authorized.\nClick '1. Install helper app', then '2. Start'.",
}

def run(args, timeout=120):
    return subprocess.run(args, env=ENV, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          creationflags=FLAGS, timeout=timeout)

def log(text):
    messages.put(text)

def read_devices():
    try:
        out = run([ADB, "devices"], timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return "no_adb", None
    devices = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1]))
    ready = [s for s, st in devices if st == "device"]
    if len(devices) > 1 and len(ready) != 1:
        return "multiple", None
    if ready:
        return "ready", ready[0]
    if devices:
        serial, state = devices[0]
        return state, serial
    return "none", None

def install_helper(serial):
    log("Installing the helper app. If the phone asks, tap Install.")
    r = run([ADB, "-s", serial, "install", "-r", APK], timeout=240)
    output = (r.stdout + r.stderr).strip()
    if r.returncode == 0 and "Success" in output:
        log("Helper app installed. Now click '2. Start'.")
        return True
    if "INSTALL_FAILED_USER_RESTRICTED" in output:
        log("The phone blocked the install. Turn on 'Install via USB' in Developer options "
            "(Xiaomi, Redmi, POCO: also turn on 'USB debugging (Security settings)'), then click Install again.")
    elif "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in output or "INSTALL_FAILED_VERSION_DOWNGRADE" in output:
        log("An older Gnirehtet helper is on the phone. Uninstall 'Gnirehtet' from the phone, then click Install again.")
    else:
        log("Install failed. If the phone showed a security warning, tap 'Install anyway' and try again.\n" + output)
    return False

def start_relay(serial):
    global relay
    relay = subprocess.Popen([GNIREHTET, "run", serial], env=ENV, creationflags=FLAGS,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace")
    threading.Thread(target=pump_output, args=(relay,), daemon=True).start()
    log("Starting. On the phone, tap OK when asked to set up a VPN connection.")

def pump_output(proc):
    for line in proc.stdout:
        if line.strip():
            log(line.strip())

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

def on_install():
    if current["serial"]:
        background(install_helper, current["serial"])

def on_start():
    serial = current["serial"]
    if serial and not relay_running():
        background(lambda: install_helper(serial) and start_relay(serial))

def on_stop():
    background(stop_relay, current["serial"])

def on_close():
    if relay_running():
        stop_relay(current["serial"])
    root.destroy()

def append_log(text):
    log_box.config(state="normal")
    log_box.insert("end", text + "\n")
    log_box.see("end")
    log_box.config(state="disabled")

def pump_messages():
    while True:
        try:
            append_log(messages.get_nowait())
        except queue.Empty:
            break
    root.after(150, pump_messages)

def refresh():
    global relay
    if relay is not None and relay.poll() is not None:
        relay = None
        log("Internet sharing ended. Click '2. Start' to turn it on again.")
    state, serial = read_devices()
    current["state"], current["serial"] = state, serial

    if relay_running():
        status.config(text="Internet sharing is ON", fg="green")
        guide.config(text="Keep this window open. Click Stop to turn it off.")
    else:
        colors = {"ready": "green", "none": "red", "multiple": "red",
                  "unauthorized": "orange", "offline": "orange"}
        labels = {"ready": "Phone connected", "none": "No phone found",
                  "unauthorized": "Phone needs your approval", "offline": "Phone not responding",
                  "multiple": "Too many devices", "no_adb": "adb missing"}
        status.config(text=labels.get(state, f"Phone state: {state}"),
                      fg=colors.get(state, "gray"))
        guide.config(text=GUIDE.get(state, "Replug the cable and try again."))

    ready = state == "ready" and not busy
    install_btn.config(state="normal" if ready else "disabled")
    start_btn.config(state="normal" if ready and not relay_running() else "disabled")
    root.after(2000, refresh)

root = tk.Tk()
root.title("Gnirehtet - Internet sharing for Android")
root.geometry("600x620")
root.resizable(False, False)
root.protocol("WM_DELETE_WINDOW", on_close)

tk.Label(root, text="Gnirehtet", font=("Segoe UI", 16, "bold")).pack(pady=(12, 2))
status = tk.Label(root, text="Checking phone...", font=("Segoe UI", 12, "bold"), fg="gray")
status.pack(pady=(4, 6))
guide = tk.Label(root, text="", font=("Segoe UI", 10), justify="left",
                 wraplength=540, anchor="w")
guide.pack(padx=20, fill="x")

buttons = tk.Frame(root)
buttons.pack(pady=10)
install_btn = tk.Button(buttons, text="1. Install helper app", width=20,
                        command=on_install, state="disabled")
start_btn = tk.Button(buttons, text="2. Start", width=14,
                      command=on_start, state="disabled")
stop_btn = tk.Button(buttons, text="Stop", width=14, command=on_stop)
install_btn.grid(row=0, column=0, padx=4)
start_btn.grid(row=0, column=1, padx=4)
stop_btn.grid(row=0, column=2, padx=4)

log_box = scrolledtext.ScrolledText(root, height=14, font=("Consolas", 9), state="disabled")
log_box.pack(padx=20, pady=(6, 16), fill="both", expand=True)

log("Connect your phone and follow the steps shown above.")
pump_messages()
refresh()
root.mainloop()
