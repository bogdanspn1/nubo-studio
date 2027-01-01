#ifndef StudioVersion
  #error StudioVersion is required
#endif

[Setup]
AppId=com.github.bogdanspn1.nubostudio
AppName=NUBO Studio
AppVersion={#StudioVersion}
VersionInfoVersion={#StudioVersion}.0
DefaultDirName={localappdata}\Programs\NUBO Studio
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\NUBO Studio.exe
OutputDir=..\dist\installers
OutputBaseFilename=NUBO-Studio-{#StudioVersion}-Windows-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "..\dist\NUBO Studio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\NUBO Studio"; Filename: "{app}\NUBO Studio.exe"
Name: "{autodesktop}\NUBO Studio"; Filename: "{app}\NUBO Studio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NUBO Studio.exe"; Description: "{cm:LaunchProgram,NUBO Studio}"; Flags: nowait postinstall skipifsilent
