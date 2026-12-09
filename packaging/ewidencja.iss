; Installer for "Ewidencja przebiegu pojazdu" (Inno Setup 6). Built by packaging/build.py, which passes
; the version: ISCC /DAppVersion=1.0.0 packaging\ewidencja.iss
;
; - installs for the current user only (no administrator rights needed)
; - Start menu shortcut, desktop shortcut (can be unticked), normal uninstall in Windows Settings
; - the user's data lives in Documents\Ewidencja przebiegu and is NOT removed by uninstall/updates

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "Ewidencja przebiegu pojazdu"
#define AppExe "Ewidencja.exe"

[Setup]
; Never change AppId: Windows uses it to recognise updates of the same program.
AppId={{8F6C2B1E-4D3A-4E7B-9C1A-2B5E7D9F0A11}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\build\installer
OutputBaseFilename=Ewidencja-instalator-{#AppVersion}
SetupIconFile=..\assets\ewidencja.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\build\dist\Ewidencja\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; an update replaces the program files completely (old leftovers removed); user data is elsewhere
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
