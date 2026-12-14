; Instalador de Winos para Windows (Inno Setup 6). Lo compila build.ps1.
#define AppVersion "2.0.0"

[Setup]
AppId={{8C5E2F0A-4B7D-4E39-9A61-3F7C2D9B5E10}
AppName=Winos
AppVersion={#AppVersion}
AppVerName=Winos {#AppVersion}
AppPublisher=Winos
DefaultDirName={autopf}\Winos
DefaultGroupName=Winos
DisableProgramGroupPage=yes
DisableDirPage=auto
DisableReadyPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern
WizardSizePercent=100
WizardImageFile=wizard.bmp
WizardSmallImageFile=wizard-small.bmp
SetupIconFile=..\winos\assets\winos.ico
UninstallDisplayIcon={app}\Winos.exe
UninstallDisplayName=Winos
OutputDir=..\dist
OutputBaseFilename=Winos-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=auto
UsePreviousLanguage=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "pt"; MessagesFile: "compiler:Languages\Portuguese.isl"
Name: "nl"; MessagesFile: "compiler:Languages\Dutch.isl"
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[CustomMessages]
en.SendTo=Send to iPhone
es.SendTo=Enviar al iPhone
fr.SendTo=Envoyer à l'iPhone
de.SendTo=An iPhone senden
it.SendTo=Invia all'iPhone
pt.SendTo=Enviar para o iPhone
nl.SendTo=Naar iPhone sturen
pl.SendTo=Wyślij na iPhone'a
tr.SendTo=iPhone'a gönder
en.Autostart=Start Winos with Windows (recommended)
es.Autostart=Iniciar Winos con Windows (recomendado)
fr.Autostart=Lancer Winos avec Windows (recommandé)
de.Autostart=Winos mit Windows starten (empfohlen)
it.Autostart=Avvia Winos con Windows (consigliato)
pt.Autostart=Iniciar o Winos com o Windows (recomendado)
nl.Autostart=Winos starten met Windows (aanbevolen)
pl.Autostart=Uruchamiaj Winos z systemem Windows (zalecane)
tr.Autostart=Winos'u Windows ile başlat (önerilen)
en.Firewall=Allowing Winos on your home network...
es.Firewall=Permitiendo Winos en tu red de casa...
fr.Firewall=Autorisation de Winos sur votre réseau domestique...
de.Firewall=Winos wird im Heimnetz zugelassen...
it.Firewall=Autorizzazione di Winos sulla rete di casa...
pt.Firewall=A permitir o Winos na sua rede doméstica...
nl.Firewall=Winos toestaan op je thuisnetwerk...
pl.Firewall=Zezwalanie na Winos w sieci domowej...
tr.Firewall=Winos ev ağınızda izinlendiriliyor...
en.Launch=Open Winos
es.Launch=Abrir Winos
fr.Launch=Ouvrir Winos
de.Launch=Winos öffnen
it.Launch=Apri Winos
pt.Launch=Abrir o Winos
nl.Launch=Winos openen
pl.Launch=Otwórz Winos
tr.Launch=Winos'u aç

[Messages]
; Antes de instalar se avisa de los cambios en el sistema (Firewall y clic derecho).
en.SelectTasksLabel2=Winos will also add a Windows Firewall rule so your iPhone can connect (local network only), and a “Send to iPhone” option to the right-click menu. Everything is removed when you uninstall. Choose the optional tasks below, then click Next.
es.SelectTasksLabel2=Winos añadirá también una regla al Firewall de Windows para que tu iPhone pueda conectarse (solo en tu red local) y la opción «Enviar al iPhone» al clic derecho. Todo se quita al desinstalar. Elige las tareas opcionales y pulsa Siguiente.
fr.SelectTasksLabel2=Winos ajoutera aussi une règle au pare-feu Windows pour que votre iPhone puisse se connecter (réseau local uniquement) et l'option « Envoyer à l'iPhone » au clic droit. Tout est supprimé à la désinstallation. Choisissez les tâches facultatives, puis cliquez sur Suivant.
de.SelectTasksLabel2=Winos fügt außerdem eine Regel zur Windows-Firewall hinzu, damit sich Ihr iPhone verbinden kann (nur im lokalen Netzwerk), sowie die Option „An iPhone senden“ im Kontextmenü. Bei der Deinstallation wird alles entfernt. Wählen Sie die optionalen Aufgaben aus und klicken Sie auf „Weiter“.
it.SelectTasksLabel2=Winos aggiungerà anche una regola al Firewall di Windows perché il tuo iPhone possa connettersi (solo rete locale) e l'opzione «Invia all'iPhone» nel menu del clic destro. Tutto viene rimosso con la disinstallazione. Scegli le attività facoltative e fai clic su Avanti.
pt.SelectTasksLabel2=O Winos vai também adicionar uma regra à Firewall do Windows para que o seu iPhone se possa ligar (só na rede local) e a opção «Enviar para o iPhone» no menu do botão direito. Tudo é removido ao desinstalar. Escolha as tarefas opcionais e clique em Seguinte.
nl.SelectTasksLabel2=Winos voegt ook een regel toe aan de Windows Firewall zodat je iPhone verbinding kan maken (alleen lokaal netwerk), en de optie 'Naar iPhone sturen' in het rechtsklikmenu. Alles wordt verwijderd als je Winos verwijdert. Kies de optionele taken en klik op Volgende.
pl.SelectTasksLabel2=Winos doda też regułę do Zapory systemu Windows, aby iPhone mógł się połączyć (tylko w sieci lokalnej), oraz opcję „Wyślij na iPhone'a” w menu prawego przycisku myszy. Wszystko zostanie usunięte podczas odinstalowania. Wybierz zadania opcjonalne i kliknij Dalej.
tr.SelectTasksLabel2=Winos ayrıca iPhone'unuzun bağlanabilmesi için Windows Güvenlik Duvarı'na bir kural (yalnızca yerel ağ) ve sağ tık menüsüne «iPhone'a gönder» seçeneğini ekler. Winos kaldırıldığında hepsi silinir. İsteğe bağlı görevleri seçin ve İleri'ye tıklayın.

[Tasks]
Name: "autostart"; Description: "{cm:Autostart}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\Winos\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Winos"; Filename: "{app}\Winos.exe"; AppUserModelID: "Winos.App"
Name: "{autodesktop}\Winos"; Filename: "{app}\Winos.exe"; Tasks: desktopicon
Name: "{usersendto}\{cm:SendTo}"; Filename: "{app}\Winos.exe"; Parameters: "--send"; IconFilename: "{app}\Winos.exe"

[Registry]
; clic derecho → «Enviar al iPhone» en archivos y carpetas
Root: HKLM; Subkey: "Software\Classes\*\shell\Winos.Send"; ValueType: string; ValueName: "MUIVerb"; ValueData: "{cm:SendTo}"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\*\shell\Winos.Send"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\Winos.exe,0"
Root: HKLM; Subkey: "Software\Classes\*\shell\Winos.Send"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\*\shell\Winos.Send\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Winos.exe"" --send ""%1"""
Root: HKLM; Subkey: "Software\Classes\Directory\shell\Winos.Send"; ValueType: string; ValueName: "MUIVerb"; ValueData: "{cm:SendTo}"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\Directory\shell\Winos.Send"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\Winos.exe,0"
Root: HKLM; Subkey: "Software\Classes\Directory\shell\Winos.Send\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Winos.exe"" --send ""%1"""
; protocolo winos: (clic en notificaciones) e identidad de las notificaciones
Root: HKCU; Subkey: "Software\Classes\winos"; ValueType: string; ValueName: ""; ValueData: "URL:Winos"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\winos"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\winos\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Winos.exe"" --uri ""%1"""
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\Winos.App"; ValueType: string; ValueName: "DisplayName"; ValueData: "Winos"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\Winos.App"; ValueType: string; ValueName: "IconUri"; ValueData: "{app}\winos\assets\winos.png"
; arranque con Windows
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Winos"; ValueData: """{app}\Winos.exe"" --background"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Winos"""; Flags: runhidden; StatusMsg: "{cm:Firewall}"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""Winos"" dir=in action=allow program=""{app}\Winos.exe"" enable=yes profile=any remoteip=localsubnet"; Flags: runhidden; StatusMsg: "{cm:Firewall}"
Filename: "{app}\Winos.exe"; Description: "{cm:Launch}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallRun]
Filename: "{app}\Winos.exe"; Parameters: "--quit"; Flags: runhidden; RunOnceId: "QuitWinos"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Winos"""; Flags: runhidden; RunOnceId: "DelFirewall"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Winos\webview"
Type: filesandordirs; Name: "{localappdata}\Winos\outbox"

[Code]
procedure StopRunningWinos();
var Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\Winos.exe')) then
    Exec(ExpandConstant('{app}\Winos.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRunningWinos();
  Result := '';
end;
