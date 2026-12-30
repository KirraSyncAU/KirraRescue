; KirraRescue Desktop - Inno Setup script (Setup EXE installer)
; Build on Windows: Build-All.cmd  (installs Python/Inno/WiX via winget)
; User download is this Setup EXE (plus MSI and Portable ZIP) - never a build kit.
; Tray icon opens KirraRescue in the browser; local service (app.py +
; recovery.py + windows_engine.py native disk engine, admin elevation)
; bundled, or connect to KirraNAS/Rescue server from tray menu.
#define MyAppName "KirraRescue"
#define MyAppVersion "0.6.11"
#define MyAppPublisher "KirraSyncAU"

[Setup]
AppId={{7C4E2A91-3B6D-4F08-9E51-2A91C4E73B6D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://github.com/KirraSyncAU/KirraRescue
DefaultDirName={autopf}\KirraRescue
DefaultGroupName=KirraRescue
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\downloads
OutputBaseFilename=KirraRescue-Setup-{#MyAppVersion}
SetupIconFile=kirrarescue.ico
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\kirrarescue.ico

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\windows\KirraRescueTray.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "kirrarescue.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\app.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\account_recovery.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\recovery.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\windows_engine.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\boot_usb.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\storage_module.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_images.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_drivers.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_kirraapps.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_essential8.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_kirrasecure.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\oem_builder.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\postinstall.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\image_restore.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\browse_sources.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\windows_iso.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\portable_package.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\assets\icon.png"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "..\..\assets\boot-icon.png"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "..\..\VERSION"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Dirs]
Name: "{commonappdata}\KirraRescue"; Permissions: users-modify

[Icons]
Name: "{group}\KirraRescue"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\KirraRescueTray.ps1"" -Open"; IconFilename: "{app}\kirrarescue.ico"
Name: "{group}\Open KirraRescue in browser"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\KirraRescueTray.ps1"" -Open"; IconFilename: "{app}\kirrarescue.ico"
Name: "{group}\Uninstall KirraRescue"; Filename: "{uninstallexe}"
Name: "{commonstartup}\KirraRescue Tray"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\KirraRescueTray.ps1"""; IconFilename: "{app}\kirrarescue.ico"

[Registry]
Root: HKLM; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "KirraRescueTray"; ValueData: "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\KirraRescueTray.ps1"""; Flags: uninsdeletevalue

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\KirraRescueTray.ps1"" -Open"; Description: "Open KirraRescue portal in browser"; Flags: postinstall nowait skipifsilent runasoriginaluser

[UninstallDelete]
Type: files; Name: "{commonappdata}\KirraRescue\tray-config.json"; Check: DeleteData
Type: files; Name: "{commonappdata}\KirraRescue\kirrarescue-tray.log"; Check: DeleteData

[Code]
var DeleteDataAsked: Boolean; DeleteDataAnswer: Boolean;
function DeleteData: Boolean;
begin
  if not IsUninstaller then Result := False
  else if DeleteDataAsked then Result := DeleteDataAnswer
  else begin
    DeleteDataAsked := True;
    DeleteDataAnswer := MsgBox('Delete KirraRescue settings/data as well?' + #13#10 +
      'Yes = complete removal. No = keep settings for reinstall/upgrade.',
      mbConfirmation, MB_YESNO) = IDYES;
    Result := DeleteDataAnswer;
  end;
end;
