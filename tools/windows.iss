[Setup]
AppName=Mooncult
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Mooncult
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
DisableProgramGroupPage=yes
OutputDir=..\build\installer
OutputBaseFilename=Mooncult-{#AppVersion}-windows-x64
UninstallDisplayIcon={app}\Mooncult.exe

[Files]
Source: "..\build\desktop\Mooncult\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\Mooncult"; Filename: "{app}\Mooncult.exe"; Parameters: "--open"

[Run]
Filename: "{app}\Mooncult.exe"; Parameters: "--open"; Description: "Open Mooncult"; Flags: postinstall nowait skipifsilent
