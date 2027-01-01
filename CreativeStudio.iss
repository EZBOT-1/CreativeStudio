[Setup]
AppId={{43AE3477-33CB-4E19-959C-080027F94C61}
AppName=Creative Studio
#define StudioVersion "0.9.319"
#ifndef StudioDist
  #define StudioDist "studio-dist"
#endif
AppVersion={#StudioVersion}
AppPublisher=Creative Studio
DefaultDirName={code:DefaultInstallDirectory}
UsePreviousAppDir=no
DefaultGroupName=Creative Studio
DisableProgramGroupPage=yes
DisableDirPage=no
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
SetupIconFile=studio\assets\app-icon.ico
UninstallDisplayIcon={app}\CreativeStudio.exe
OutputDir=..\outputs
OutputBaseFilename=Creative Studio Setup {#StudioVersion}
Compression=lzma2
SolidCompression=yes
SetupLogging=yes
CloseApplications=yes
AppMutex=Local\CreativeStudio.Desktop
VersionInfoDescription=Creative Studio installer
VersionInfoVersion={#StudioVersion}

[Tasks]
Name: setupcomponents; Description: "Set up missing required tools when Creative Studio opens (may download several GB)"; GroupDescription: "Optional setup:"; Flags: unchecked
Name: desktopicon; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "studio\Hardware Compatibility.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\studio_experience.css"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\chat_message_queue.css"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\voice_studio.css"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StudioDist}\CreativeStudio\*"; DestDir: "{app}"; Excludes: "\_internal\VCRUNTIME140.dll,\_internal\dbghelp.dll,\_internal\dbgcore.dll,\CreativeStudio-Web.exe,\browser-data\*,\app-settings.json,\appearance.json,\background.json,\desktop-tutorials.json"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#StudioDist}\CreativeStudio\_internal\VCRUNTIME140.dll"; DestDir: "{app}\_internal"
Source: "{#StudioDist}\CreativeStudio\_internal\dbghelp.dll"; DestDir: "{app}\_internal"
Source: "{#StudioDist}\CreativeStudio\_internal\dbgcore.dll"; DestDir: "{app}\_internal"
Source: "studio\*.py"; DestDir: "{app}"; Excludes: "test_*.py"; Flags: ignoreversion
Source: "studio\*.js"; DestDir: "{app}"; Excludes: "test_*.js"; Flags: ignoreversion
Source: "studio\index.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\studio_web.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\studio_phone.css"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\phone_dictation.css"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\world_scene_editor.css"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\training_studio.css"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\readable.css"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\studio_tutorials.css"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\MCP-Setup.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\README.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Start-Creative-Studio.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\assets\*"; DestDir: "{app}\assets"; Excludes: "model-extras.json,printers.json,*.pyc,*.pyo,\__pycache__\*"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "studio\assets\model-extras.json"; DestDir: "{app}\assets"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "studio\assets\printers.json"; DestDir: "{app}\assets"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "studio\Release Notes 0.9.185.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.186.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy
Source: "vc_redist.x64.exe"; Flags: dontcopy

Source: "studio\Release Notes 0.9.187.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.188.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.189.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.191.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.192.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.193.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.194.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.195.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.196.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.197.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.198.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.199.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.200.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "studio\Release Notes 0.9.289.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.292.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.293.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.297.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.298.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.299.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.300.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.301.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.302.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.317.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.318.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "studio\Release Notes 0.9.319.txt"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
Type: files; Name: "{app}\CreativeStudio-Web.exe"
Type: files; Name: "{autoprograms}\Creative Studio Web.lnk"
Type: files; Name: "{autoprograms}\Creative Studio Web (Private Wi-Fi).lnk"

[INI]
Filename: "{app}\studio-version.ini"; Section: "Creative Studio"; Key: "Version"; String: "{#StudioVersion}"; Flags: uninsdeleteentry uninsdeletesectionifempty

[Icons]
Name: "{autoprograms}\Creative Studio"; Filename: "{app}\CreativeStudio.exe"; WorkingDir: "{app}"; IconFilename: "{app}\assets\app-icon.ico"; AppUserModelID: "CreativeStudio.Desktop"
Name: "{autodesktop}\Creative Studio"; Filename: "{app}\CreativeStudio.exe"; WorkingDir: "{app}"; IconFilename: "{app}\assets\app-icon.ico"; AppUserModelID: "CreativeStudio.Desktop"; Tasks: desktopicon

[Run]
Filename: "{app}\CreativeStudio.exe"; Parameters: "--setup-required-components"; Description: "Open Creative Studio"; Flags: nowait postinstall runasoriginaluser skipifsilent; Tasks: setupcomponents
Filename: "{app}\CreativeStudio.exe"; Description: "Open Creative Studio"; Flags: nowait postinstall runasoriginaluser skipifsilent; Tasks: not setupcomponents

[UninstallRun]
Filename: "{app}\CreativeStudio.exe"; Parameters: "--cleanup-backends"; Flags: runhidden skipifdoesntexist; RunOnceId: "CleanupUnusedBackends"

[Code]
const
  StudioUninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{43AE3477-33CB-4E19-959C-080027F94C61}_is1';
  FixedDrive = 3;

function GetDriveType(RootPath: String): Cardinal;
  external 'GetDriveTypeW@kernel32.dll stdcall';

function ExistingStudioDirectory(RegistryRoot: Integer): String;
var Folder: String;
begin
  Result := '';
  if RegQueryStringValue(RegistryRoot, StudioUninstallKey, 'InstallLocation', Folder) and
    (Folder <> '') and FileExists(AddBackslash(Folder) + 'CreativeStudio.exe') then
    Result := RemoveBackslashUnlessRoot(Folder);
end;

function DefaultInstallDirectory(Param: String): String;
var
  Drive: Integer;
  DriveRoot, Candidate: String;
begin
  { Prefer the current user's registered installation, including custom folders. }
  Result := ExistingStudioDirectory(HKCU64);
  if Result = '' then Result := ExistingStudioDirectory(HKCU32);
  if Result = '' then Result := ExistingStudioDirectory(HKLM64);
  if Result = '' then Result := ExistingStudioDirectory(HKLM32);
  if Result <> '' then Exit;

  { Recognize both current branded and older unregistered installations. }
  Result := ExpandConstant('{localappdata}\Creative Studio\CreativeStudio');
  if FileExists(AddBackslash(Result) + 'CreativeStudio.exe') then Exit;
  Result := ExpandConstant('{localappdata}\CreativeStudioData\CreativeStudio');
  if FileExists(AddBackslash(Result) + 'CreativeStudio.exe') then Exit;
  Result := ExpandConstant('{sd}\LocalAI\CreativeStudio');
  if FileExists(AddBackslash(Result) + 'CreativeStudio.exe') then Exit;
  { Check the standard folder on local drives for older unregistered copies. }
  for Drive := Ord('C') to Ord('Z') do
  begin
    DriveRoot := Chr(Drive) + ':\';
    if GetDriveType(DriveRoot) = FixedDrive then
    begin
      Candidate := DriveRoot + 'Creative Studio\CreativeStudio';
      if FileExists(AddBackslash(Candidate) + 'CreativeStudio.exe') then
      begin
        Result := Candidate;
        Exit;
      end;
      Candidate := DriveRoot + 'LocalAI\CreativeStudio';
      if FileExists(AddBackslash(Candidate) + 'CreativeStudio.exe') then
      begin
        Result := Candidate;
        Exit;
      end;
    end;
  end;
  Result := ExpandConstant('{localappdata}\Creative Studio\CreativeStudio');
end;

var
  UpdatingStudio: Boolean;

procedure DetectUpdate();
begin
  UpdatingStudio := FileExists(AddBackslash(WizardDirValue()) + 'CreativeStudio.exe');
  if UpdatingStudio then
    WizardForm.Caption := 'Update Creative Studio'
  else
    WizardForm.Caption := 'Install Creative Studio';
end;

procedure InitializeWizard();
begin
  DetectUpdate();
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpReady then
  begin
    DetectUpdate();
    if UpdatingStudio then
    begin
      WizardForm.PageNameLabel.Caption := 'Ready to update';
      WizardForm.PageDescriptionLabel.Caption := 'Update Creative Studio in the selected folder.';
      WizardForm.NextButton.Caption := '&Update';
    end;
  end;
  if UpdatingStudio and (CurPageID = wpInstalling) then
  begin
    WizardForm.PageNameLabel.Caption := 'Updating Creative Studio';
    WizardForm.PageDescriptionLabel.Caption := 'Updating files and checking required Windows components.';
  end;
end;

function NeedsWebView2(): Boolean;
var Version: String;
begin
  Result := not ((RegQueryStringValue(HKLM32, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
                 (RegQueryStringValue(HKCU, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')));
end;





function HasVCRuntime(): Boolean;
var Installed, Major, Minor, Build: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Installed', Installed) and
    (Installed = 1) and
    RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Major', Major) and
    RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Minor', Minor) and
    RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Bld', Build) and
    ((Major > 14) or ((Major = 14) and ((Minor > 44) or ((Minor = 44) and (Build >= 35211)))));
end;

function InstallVCRuntime(var NeedsRestart: Boolean): String;
var
  Bootstrapper: String;
  ExitCode: Integer;
begin
  Result := '';
  if HasVCRuntime() then Exit;
  ExtractTemporaryFile('vc_redist.x64.exe');
  Bootstrapper := ExpandConstant('{tmp}\vc_redist.x64.exe');
  if CompareText(GetSHA256OfFile(Bootstrapper), 'cc0ff0eb1dc3f5188ae6300faef32bf5beeba4bdd6e8e445a9184072096b713b') <> 0 then
  begin
    Result := 'The bundled Microsoft Visual C++ installer failed its integrity check.';
    Exit;
  end;
  WizardForm.StatusLabel.Caption := 'Installing Microsoft Visual C++ Runtime...';
  if not ShellExec('runas', Bootstrapper, '/install /quiet /norestart', '', SW_HIDE, ewWaitUntilTerminated, ExitCode) then
    Result := 'Windows could not start the Microsoft Visual C++ installer (code ' + IntToStr(ExitCode) + '). Approve the Windows prompt and retry.'
  else if ExitCode = 3010 then
  begin
    NeedsRestart := True;
    Result := 'Restart Windows to finish installing Visual C++ and then rerun Creative Studio Setup.';
  end
  else if not HasVCRuntime() then
    Result := 'Microsoft Visual C++ Runtime could not be verified (exit code ' + IntToStr(ExitCode) + ').';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  VerificationLog: String;
  ExitCode: Integer;
begin
  if CurStep <> ssPostInstall then Exit;
  WizardForm.StatusLabel.Caption := 'Verifying Creative Studio files...';
  if not Exec(ExpandConstant('{app}\CreativeStudio.exe'), '--verify-installation',
    ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ExitCode) then
    RaiseException('Windows could not start Creative Studio for verification (code ' + IntToStr(ExitCode) + ').');
  VerificationLog := ExpandConstant('{app}\install-verification.json');
  if (ExitCode <> 0) or not FileExists(VerificationLog) then
    RaiseException('Creative Studio failed its installation check (code ' + IntToStr(ExitCode) +
      '). Check ' + VerificationLog + ' for details, then rerun setup.');
  Log('Creative Studio application files and imports verified. Optional backends are configured in the app.');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Bootstrapper: String;
  ExitCode: Integer;
begin
  Result := InstallVCRuntime(NeedsRestart);
  if (Result <> '') or NeedsRestart or not NeedsWebView2() then Exit;
  ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
  Bootstrapper := ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe');
  if CompareText(GetSHA256OfFile(Bootstrapper), 'cf2f2445fef0c5c14e372045f84998771eeb8bb01d59be4afd00692fa160082e') <> 0 then
  begin
    Result := 'The bundled WebView2 installer failed its integrity check. Download a fresh copy of Creative Studio.';
    Exit;
  end;
  WizardForm.StatusLabel.Caption := 'Installing Microsoft WebView2…';
  if not Exec(Bootstrapper, '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, ExitCode) then
    Result := 'Microsoft WebView2 could not start. Check your Windows permissions and try again.'
  else if NeedsWebView2() then
    Result := 'Microsoft WebView2 could not be verified (exit code ' + IntToStr(ExitCode) + '). Check your internet connection and try again.';
end;

