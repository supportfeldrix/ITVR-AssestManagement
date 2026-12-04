; Inno Setup script. Compile with: iscc /DAppVer=1.0.0 installer\windows\itvr-assets.iss
; Per-user install, so the data folder next to the exe stays writable without admin rights.
#ifndef AppVer
  #define AppVer "0.0.0"
#endif

[Setup]
AppName=ITVR Asset Management
AppVersion={#AppVer}
AppPublisher=ITVR Technology
DefaultDirName={localappdata}\Programs\ITVR Asset Management
DefaultGroupName=ITVR Asset Management
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=ITVR-Asset-Management-Setup-{#AppVer}
Compression=lzma2
SolidCompression=yes
UninstallDisplayName=ITVR Asset Management

[Files]
Source: "..\..\dist\itvr-assets.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "itvr-assets.env"; DestDir: "{app}"; Flags: onlyifdoesntexist

[Icons]
Name: "{group}\ITVR Asset Management"; Filename: "{app}\itvr-assets.exe"; WorkingDir: "{app}"
Name: "{group}\ITVR Asset Management settings"; Filename: "notepad.exe"; Parameters: """{app}\itvr-assets.env"""
Name: "{autodesktop}\ITVR Asset Management"; Filename: "{app}\itvr-assets.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\itvr-assets.exe"; Description: "Start ITVR Asset Management"; Flags: nowait postinstall skipifsilent
