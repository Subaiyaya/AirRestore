[Setup]
AppId=AirRestore-WebSetup-{#Edition}-1.6.1
AppName=AirRestore {#Edition} 1.6.1
AppVersion=1.6.1
VersionInfoProductName=AirRestore
VersionInfoVersion=1.6.1.0
VersionInfoProductVersion=1.6.1.0
AppPublisher=AirRestore contributors
DefaultDirName={localappdata}\Programs\AirRestore-WebSetup-{#Edition}-1.6.1
DefaultGroupName=AirRestore {#Edition} 1.6.1
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
UninstallDisplayName=AirRestore {#Edition} 1.6.1
OutputDir=..\dist
OutputBaseFilename=AirRestore-{#Edition}-Setup
Compression=none
SolidCompression=no
WizardStyle=modern
DisableProgramGroupPage=yes
DisableDirPage=no
DisableWelcomePage=no
CloseApplications=no
[Messages]
WelcomeLabel2=Setup downloads verified Python from python.org. On first launch AirRestore retrieves Python wheels from PyPI and (GPU only) PyTorch. Allow 200 MB for CPU or 2.6 GB for GPU, plus disk space. No recordings are uploaded.
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"
[Files]
Source: "{tmp}\python-runtime\*"; DestDir: "{app}"; ExternalSize: 21665567; Flags: external recursesubdirs ignoreversion
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\AirRestore {#Edition} 1.6.1"; Filename: "{app}\pythonw.exe"; Parameters: "-B start.py"; WorkingDir: "{app}"
Name: "{autodesktop}\AirRestore {#Edition} 1.6.1"; Filename: "{app}\pythonw.exe"; Parameters: "-B start.py"; WorkingDir: "{app}"; Tasks: desktopicon
[Run]
Filename: "{app}\pythonw.exe"; Parameters: "-B start.py"; WorkingDir: "{app}"; Description: "Open AirRestore"; Flags: nowait postinstall skipifsilent


[UninstallDelete]
Type: filesandordirs; Name: "{app}\AirRestoreRuntime"

[Code]
var
  PythonPage: TDownloadWizardPage;

procedure InitializeWizard;
begin
  PythonPage := CreateDownloadPage('AirRestore', 'Preparing Python (11 MB)', nil);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ExitCode: Integer;
  Cmd: String;
begin
  Result := '';
  try
    PythonPage.Clear;
    PythonPage.Add('https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip',
      'python.zip', '009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b');
    PythonPage.Show;
    try
      PythonPage.Download;
    finally
      PythonPage.Hide;
    end;
    Cmd := '-NoProfile -NonInteractive -Command "Add-Type -AssemblyName System.IO.Compression.FileSystem; ' +
      '[System.IO.Compression.ZipFile]::ExtractToDirectory(''python.zip'', ''python-runtime'')"';
    if not FileExists(ExpandConstant('{tmp}\python-runtime\python.exe')) then
      if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Cmd,
        ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, ExitCode) or (ExitCode <> 0) then
        Result := 'Could not extract the verified Python runtime. Restart setup.';
  except
    Result := GetExceptionMessage;
  end;
end;
