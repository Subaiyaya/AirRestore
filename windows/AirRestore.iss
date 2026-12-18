[Setup]
AppId=AirRestore-WebSetup-{#Edition}-1.6.2
AppName=AirRestore {#Edition} 1.6.2
AppVersion=1.6.2
VersionInfoProductName=AirRestore
VersionInfoVersion=1.6.2.0
VersionInfoProductVersion=1.6.2.0
AppPublisher=AirRestore contributors
DefaultDirName={localappdata}\Programs\AirRestore-WebSetup-{#Edition}-1.6.2
DefaultGroupName=AirRestore {#Edition} 1.6.2
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
UninstallDisplayName=AirRestore {#Edition} 1.6.2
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
WelcomeLabel2=Setup downloads verified Python from python.org. On first launch AirRestore retrieves missing verified models from Hugging Face and Python wheels from PyPI and (GPU only) PyTorch. Allow 325 MB for CPU or 2.8 GB for GPU, plus disk space. Keep the old version through first launch. Allow 5 GB extra for GPU migration. No recordings are uploaded.
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"
[Files]
Source: "{tmp}\python-runtime\*"; DestDir: "{app}"; ExternalSize: 21665567; Flags: external recursesubdirs ignoreversion
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\AirRestore {#Edition} 1.6.2"; Filename: "{app}\pythonw.exe"; Parameters: "-B start.py"; WorkingDir: "{app}"
Name: "{autodesktop}\AirRestore {#Edition} 1.6.2"; Filename: "{app}\pythonw.exe"; Parameters: "-B start.py"; WorkingDir: "{app}"; Tasks: desktopicon
[Run]
Filename: "{app}\pythonw.exe"; Parameters: "-B start.py"; WorkingDir: "{app}"; Description: "Open AirRestore"; Flags: nowait postinstall skipifsilent


[UninstallDelete]
Type: filesandordirs; Name: "{app}\AirRestoreRuntime"

[Code]
var
  PythonPage: TDownloadWizardPage;
  RemoveShared: Boolean;

function InitializeUninstall(): Boolean;
var
  Dialog: TSetupForm;
  Choice: TNewCheckBox;
  NextButton: TNewButton;
begin
  Result := True;
  RemoveShared := False;
  if UninstallSilent then
  begin
    RemoveShared := ExpandConstant('{param:PURGESHARED|0}') = '1';
    Exit;
  end;
  Dialog := CreateCustomForm;
  try
    Dialog.Caption := 'AirRestore';
    Dialog.ClientWidth := ScaleX(460);
    Dialog.ClientHeight := ScaleY(106);
    Choice := TNewCheckBox.Create(Dialog);
    Choice.Parent := Dialog;
    Choice.SetBounds(ScaleX(14), ScaleY(16), ScaleX(435), ScaleY(28));
    Choice.Caption := '一併刪除模型與執行套件（其他 CPU／GPU 版本也需要重新下載）';
    Choice.Checked := False;
    NextButton := TNewButton.Create(Dialog);
    NextButton.Parent := Dialog;
    NextButton.SetBounds(ScaleX(338), ScaleY(60), ScaleX(104), ScaleY(30));
    NextButton.Caption := '繼續';
    NextButton.Default := True;
    NextButton.ModalResult := mrOk;
    Result := Dialog.ShowModal = mrOk;
    RemoveShared := Choice.Checked;
  finally
    Dialog.Free;
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Code: Integer;
begin
  if (Step = usUninstall) and RemoveShared then
    if not Exec(ExpandConstant('{app}\python.exe'), '-B bootstrap.py --purge-shared',
      ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      SuppressibleMsgBox('無法完整移除共用檔案，請關閉其他 AirRestore。', mbError, MB_OK, IDOK);
end;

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
