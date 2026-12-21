; iscc /DVersion=0.2.0 packaging\vitalium.iss   (after PyInstaller)
#ifndef Version
  #define Version "0.2.0"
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
; Known to the other ium programs from now on, also when it is never started on its own (Corium runs it inside itself)
Filename: "{app}\Vitalium.exe"; Parameters: "--register"; Flags: runhidden waituntilterminated
Filename: "{app}\Vitalium.exe"; Description: "{cm:LaunchProgram,Vitalium}"; Flags: nowait postinstall skipifsilent
; A silent update: what was running runs again
Filename: "{app}\Vitalium.exe"; Parameters: "--wait"; Flags: nowait; Check: WasRunning

[UninstallRun]
Filename: "{app}\Vitalium.exe"; Parameters: "--quit"; RunOnceId: "Quit"; Flags: skipifdoesntexist

[UninstallDelete]
; The settings stay, the copies of the program icons go
Type: filesandordirs; Name: "{localappdata}\ium\vitalium\icons"
Type: filesandordirs; Name: "{app}\_internal"

[Code]
var
  Running: Boolean;

function WasRunning(): Boolean;
begin
  if Running then
  begin
    Sleep(2000);  // Corium, if it ran the module, takes it back when it is registered; then no copy of its own is started
    if FileExists(ExpandConstant('{localappdata}\ium\vitalium\running.lock')) then
      Running := False;
  end;
  Result := Running;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Packs: String;
begin
  if Step = usPostUninstall then
  begin
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Vitalium');
    Packs := ExpandConstant('{localappdata}\ium\packs\vitalium');
    if not FileExists(Packs + '\host.txt') then  // with it the module belongs to Corium, which goes on running it
    begin
      DelTree(Packs, True, True, True);
      DeleteFile(ExpandConstant('{localappdata}\ium\modules\vitalium.json'));
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\Vitalium.exe')) then
  begin
    Running := WizardSilent and FileExists(ExpandConstant('{localappdata}\ium\vitalium\running.lock'));
    Exec(ExpandConstant('{app}\Vitalium.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(1500);
  end;
  Result := '';
end;
