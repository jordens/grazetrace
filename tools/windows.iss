[Setup]
AppName=Grazetrace
AppPublisher=grazetrace contributors
AppPublisherURL=https://github.com/jordens/grazetrace
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Grazetrace
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
DisableProgramGroupPage=yes
OutputDir=..\build\installer
OutputBaseFilename=Grazetrace-{#AppVersion}-windows-x64
UninstallDisplayIcon={app}\Grazetrace.exe

[Files]
Source: "..\build\desktop\Grazetrace\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\Grazetrace"; Filename: "{app}\Grazetrace.exe"; Parameters: "--open"

[Run]
Filename: "{app}\Grazetrace.exe"; Parameters: "--open"; Description: "Open Grazetrace"; Flags: postinstall nowait skipifsilent
