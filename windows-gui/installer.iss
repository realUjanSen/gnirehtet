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

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: checkedonce

[Files]
Source: "dist\Gnirehtet.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "payload\*"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\Gnirehtet.exe"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\Gnirehtet.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Gnirehtet.exe"; Description: "Open Gnirehtet"; Flags: nowait postinstall skipifsilent
