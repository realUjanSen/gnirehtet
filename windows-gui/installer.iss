#ifndef MyAppVersion
  #define MyAppVersion "2.5.1.0"
#endif
#define MyAppName "Gnirehtet"
#define MyAppPublisher "Ujan Sen"

[Setup]
AppId={{6F1C2B7E-5D4A-4C8B-9E3F-2A1B0C9D8E7F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
UninstallDisplayIcon={app}\Gnirehtet.exe
OutputDir=dist
OutputBaseFilename=Gnirehtet-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: checkedonce

[Files]
Source: "dist\Gnirehtet.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "payload\*"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\Gnirehtet.exe"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\Gnirehtet.exe"; Tasks: desktopicon

[UninstallRun]
Filename: "{app}\adb.exe"; Parameters: "kill-server"; Flags: runhidden; RunOnceId: "KillAdb"

[Run]
Filename: "{app}\Gnirehtet.exe"; Description: "Open Gnirehtet"; Flags: nowait postinstall skipifsilent

[Code]
// Stop everything this installer puts in the app folder, so its files can be replaced or deleted.
// Only the copies in the Gnirehtet folder are targeted, by full path where possible.
procedure StopGnirehtet();
var
  ResultCode: Integer;
begin
  // Ask the bundled adb server to exit cleanly (this is what keeps adb.exe locked)
  Exec(ExpandConstant('{app}\adb.exe'), 'kill-server', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  // Stop the relay and the GUI if they are still running
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM gnirehtet-core.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM Gnirehtet.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  // Force-stop adb.exe if the clean shutdown did not release it
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM adb.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(1000);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopGnirehtet();
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  StopGnirehtet();
  Result := True;
end;
