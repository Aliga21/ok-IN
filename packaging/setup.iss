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

[Run]
Filename: "{app}\ok-IN.exe"; WorkingDir: "{app}"; Flags: nowait runascurrentuser; Check: IsAppUpdate

[Code]
function OpenProcess(Access: DWORD; Inherit: Boolean; PID: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function IsAppUpdate: Boolean;
begin
  Result := StrToIntDef(ExpandConstant('{param:OKINUPDATE|0}'), 0) > 0;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  OldApp: THandle;
begin
  Result := '';
  if not IsAppUpdate then Exit;
  if DirExists(ExpandConstant('{app}\.git')) or DirExists(ExpandConstant('{app}\.venv')) then
  begin
    Result := '安装位置是源码目录，请选择其他文件夹。';
    Exit;
  end;
  OldApp := OpenProcess($00100000, False, StrToInt(ExpandConstant('{param:OKINUPDATE|0}')));
  if OldApp <> 0 then
  begin
    if WaitForSingleObject(OldApp, 30000) <> 0 then
      Result := '旧版 ok-IN 尚未退出，请退出后重试。';
    CloseHandle(OldApp);
  end;
end;
