; iscc /DVersion=0.1.0 packaging\vitalium.iss   (after PyInstaller)
#ifndef Version
  #define Version "0.1.0"
#endif

[Setup]
AppId={{B2D41E0A-93C7-4D5F-8E26-5C1F7A90D3E4}
AppName=Vitalium
AppVersion={#Version}
AppPublisher=Murat Emre Biçici
DefaultDirName={autopf}\Vitalium
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=Vitalium-{#Version}-setup
SetupIconFile=vitalium.ico
UninstallDisplayIcon={app}\Vitalium.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Vitalium\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Vitalium"; Filename: "{app}\Vitalium.exe"

[Run]
Filename: "{app}\Vitalium.exe"; Description: "{cm:LaunchProgram,Vitalium}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Vitalium.exe"; Parameters: "--quit"; RunOnceId: "Quit"; Flags: skipifdoesntexist

[UninstallDelete]
; The settings stay, the copies of the program icons go
Type: filesandordirs; Name: "{localappdata}\ium\vitalium\icons"
Type: files; Name: "{localappdata}\ium\modules\vitalium.json"

[Code]
procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usPostUninstall then
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Vitalium');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\Vitalium.exe')) then
  begin
    Exec(ExpandConstant('{app}\Vitalium.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(1500);
  end;
  Result := '';
end;
