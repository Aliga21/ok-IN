[Setup]
AppId=Aliga21.ok-IN
AppName=ok-IN
AppVersion={#Version}
AppPublisher=Aliga21
AppPublisherURL=https://github.com/Aliga21/ok-IN
AppUpdatesURL=https://github.com/Aliga21/ok-IN/releases/latest
DefaultDirName={autopf}\ok-IN
DefaultGroupName=ok-IN
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
WizardStyle=modern
OutputDir=..\dist
OutputBaseFilename=ok-IN-{#Version}-windows-x64-setup
SetupIconFile=..\icons\icon.ico
UninstallDisplayIcon={app}\ok-IN.exe
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "zhcn"; MessagesFile: "{#ChineseMessages}"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[Icons]
Name: "{group}\ok-IN"; Filename: "{app}\ok-IN.exe"; WorkingDir: "{app}"; IconFilename: "{app}\icons\icon.ico"; AppUserModelID: "Aliga21.ok-IN"
Name: "{autodesktop}\ok-IN"; Filename: "{app}\ok-IN.exe"; WorkingDir: "{app}"; IconFilename: "{app}\icons\icon.ico"; AppUserModelID: "Aliga21.ok-IN"; Tasks: desktopicon
