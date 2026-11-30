; 미니프로그램천국 설치 파일(Inno Setup 6). scripts/build.ps1 이 ISCC로 컴파일한다.
; 관리자 권한 없이 현재 사용자에게 설치한다(%LOCALAPPDATA%\Programs\MiniHeaven).
; 그래야 처음 쓸 때 받는 문서 엔진과 엔진 업데이트를 앱 폴더에 쓸 수 있다.

#ifndef AppVersion
  #define AppVersion "0.6.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\build\dist\MiniHeaven"
#endif

[Setup]
AppId={{6B8E3A52-5C1E-4F7A-9D3B-2A7C1E9F4D10}
AppName=미니프로그램천국
AppVersion={#AppVersion}
AppVerName=미니프로그램천국 {#AppVersion}
AppPublisher=chosikdongmul
AppPublisherURL=https://github.com/chosikdongmul
AppCopyright=© 2026 chosikdongmul
DefaultDirName={localappdata}\Programs\MiniHeaven
DefaultGroupName=미니프로그램천국
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=MiniHeaven-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\MiniHeaven.exe
UninstallDisplayName=미니프로그램천국
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; 설치 창 모양: 윈도우 밝기 설정을 따라 라이트·다크(앱 기본 테마 색), 선 없이 깔끔하게
; 그림은 scripts/make_installer_art.py 가 만든다(캐릭터·앱 색). 여러 크기 중 화면 배율에 맞는 것을 고른다.
WizardStyle=modern dynamic windows11 hidebevels
; 환영 쪽(큰 그림)을 보여 준다(Inno Setup 6 기본은 숨김)
DisableWelcomePage=no
WizardBackColor=#F5F6FA
WizardBackColorDynamicDark=#14161C
WizardImageFile=art\wizard-light-202.png,art\wizard-light-336.png,art\wizard-light-534.png
WizardImageFileDynamicDark=art\wizard-dark-202.png,art\wizard-dark-336.png,art\wizard-dark-534.png
WizardSmallImageFile=art\small-58.png,art\small-97.png,art\small-159.png
WizardSmallImageFileDynamicDark=art\small-58.png,art\small-97.png,art\small-159.png
WizardBackImageFile=art\back-light-596.png,art\back-light-994.png,art\back-light-1630.png
WizardBackImageFileDynamicDark=art\back-dark-596.png,art\back-dark-994.png,art\back-dark-1630.png
CloseApplications=yes

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Messages]
; 기본 한국어 문구를 앱 말투(짧고 평범한 존댓말)로
korean.WelcomeLabel1=미니프로그램천국에 오신 걸 환영해요
korean.WelcomeLabel2=자주 쓰는 작은 도구 40여 개를 한곳에 모았어요.%n영상·소리·문서·사진을 바꾸고 줄이고 합칠 수 있어요.%n%n파일은 이 PC 밖으로 나가지 않아요. 관리자 권한 없이 설치돼요.
korean.ClickNext=[다음]을 누르면 계속해요. 설치하지 않으려면 [취소]를 눌러 주세요.
korean.SelectDirDesc=어디에 설치할까요?
korean.SelectDirLabel3=아래 폴더에 설치해요.
korean.SelectDirBrowseLabel=그대로 두려면 [다음]을, 바꾸려면 [찾아보기]를 눌러 주세요.
korean.WizardSelectTasks=바로 가기와 추가 기능
korean.SelectTasksDesc=함께 해 둘 것을 골라 주세요.
korean.SelectTasksLabel2=필요한 것만 골라 주세요. 나중에 다시 설치해서 바꿀 수 있어요.
korean.WizardReady=설치할 준비가 됐어요
korean.ReadyLabel1=[설치]를 누르면 미니프로그램천국을 설치해요.
korean.ReadyLabel2a=[설치]를 누르면 설치를 시작해요. 고칠 것이 있으면 [뒤로]를 눌러 주세요.
korean.ReadyLabel2b=[설치]를 누르면 설치를 시작해요.
korean.WizardInstalling=설치하는 중
korean.InstallingLabel=미니프로그램천국을 설치하고 있어요. 잠시만 기다려 주세요.
korean.FinishedHeadingLabel=설치를 마쳤어요
korean.FinishedLabelNoIcons=미니프로그램천국을 설치했어요.
korean.FinishedLabel=미니프로그램천국을 설치했어요. 시작 메뉴에서 찾을 수 있어요.%n%n파일을 창에 끌어다 놓으면 쓸 수 있는 도구를 알려 드려요.
korean.ClickFinish=[마침]을 누르면 이 창이 닫혀요.

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 바로 가기 만들기"; GroupDescription: "바로 가기:"
Name: "contextmenu"; Description: "탐색기 오른쪽 클릭 메뉴에 '미니프로그램천국으로 열기' 넣기"; GroupDescription: "추가 기능:"

[Registry]
; 현재 사용자에게만(관리자 권한 불필요). 지우면 함께 지워진다. 윈도우 11에서는 '더 많은 옵션 표시' 안에 보인다.
Root: HKCU; Subkey: "Software\Classes\*\shell\MiniHeaven"; ValueType: string; ValueName: ""; ValueData: "미니프로그램천국으로 열기"; Flags: uninsdeletekey; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\*\shell\MiniHeaven"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\MiniHeaven.exe"",0"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\*\shell\MiniHeaven"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\*\shell\MiniHeaven\command"; ValueType: string; ValueName: ""; ValueData: """{app}\MiniHeaven.exe"" --open ""%1"""; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\Directory\shell\MiniHeaven"; ValueType: string; ValueName: ""; ValueData: "미니프로그램천국으로 열기"; Flags: uninsdeletekey; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\Directory\shell\MiniHeaven"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\MiniHeaven.exe"",0"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\Directory\shell\MiniHeaven\command"; ValueType: string; ValueName: ""; ValueData: """{app}\MiniHeaven.exe"" --open ""%1"""; Tasks: contextmenu

[InstallDelete]
; 새 버전으로 덮어 설치할 때 옛 프로그램 파일을 먼저 지운다(없어진 도구가 남아 메뉴에 다시 나오지 않게).
; 처음 쓸 때 받은 엔진·모델이 든 {app}\engines 는 건드리지 않는다.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\미니프로그램천국"; Filename: "{app}\MiniHeaven.exe"
Name: "{group}\미니프로그램천국 사용 설명서"; Filename: "{app}\사용 설명서.html"
Name: "{group}\미니프로그램천국 지우기"; Filename: "{uninstallexe}"
Name: "{userdesktop}\미니프로그램천국"; Filename: "{app}\MiniHeaven.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MiniHeaven.exe"; Description: "미니프로그램천국 실행하기"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 처음 쓸 때 받은 엔진(LibreOffice 등)과 업데이트한 엔진도 함께 지운다. 설정(%APPDATA%\MiniHeaven)은 남긴다.
Type: filesandordirs; Name: "{app}\engines"
