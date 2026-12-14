# 미니프로그램천국 (mini-heaven)

자주 찾는 작은 유틸리티 40여 개를 모은 Windows용 개인 데스크톱 앱. 파일은 PC 밖으로 나가지 않는다.
마스코트(임시 이름 "뭉개", 흰 구름)는 장식일 뿐이고 메뉴·도구 이름·화면은 평범한 유틸리티 앱 그대로다.
기획서 전문은 `docs/plan.md`. 사용자는 본인·가족·지인(컴퓨터를 잘 모르는 사람 포함).

## 설계 원칙

1. 오프라인 우선: 인터넷은 유튜브 다운로드와 엔진 업데이트(그리고 처음 쓸 때 받는 큰 엔진·AI 모델)에만 쓴다.
2. 원본 보존: 결과는 항상 새 파일. 기본 위치는 원본 옆, 이름은 `원본이름_작업명.확장자`, 같은 이름이 있으면 ` (2)`처럼 번호.
3. 한 화면 한 작업: 도구마다 파일 넣기 → 옵션 고르기 → 실행, 3단계를 넘기지 않는다. 기본값만으로 쓸만한 결과.
4. 캐릭터는 대기·진행·완료·실패 순간에만, 구석에 작게. 작업 영역을 가리거나 클릭을 막지 않는다. 설정에서 숨길 수 있다.
5. 도구 하나 = 폴더 하나(`app/tools/<tool_id>/manifest.json + tool.py`). 폴더만 추가하면 홈·메뉴·검색·추천에 나타난다.

## 기술 구성

- Python 3.14(`.venv`), pywebview 6 창(WebView2) + React/TypeScript/Vite 화면(`ui/`).
- 화면 ↔ 백엔드: pywebview `js_api`(`app/api.py`) 함수 호출, 백엔드 → 화면은 `window` 의 `mh` CustomEvent(`app/core/events.py`).
- 작업: `app/core/jobs.py` 큐, 동시에 2개 실행, 나머지는 줄. 도구는 `run(ctx, inputs, options)` 하나만 구현한다.
- 영상·소리: `app/core/media.py`(ffprobe 정보, 진행률 붙여 FFmpeg 실행, 코덱 고르기, 썸네일 띠·파형).
  미리보기 재생은 `app/core/mediaserver.py`(127.0.0.1, 비밀 주소, 넣은 파일만, Range 지원).
- 다운로드: `app/core/ytdlp.py`(yt-dlp 인자·정보·진행률·오류 분류), 엔진 업데이트 `app/core/updater.py`(공식 릴리스, SHA-256 확인, yt-dlp·Deno만).
  엔진이 파일 이름을 정하는 작업은 `ctx.new_output_dir()` 임시 폴더에 받고, 성공하면 저장 위치로 옮긴다.
- 문서: `app/core/pdf.py`(PyMuPDF), `app/core/office.py`(LibreOffice 헤드리스, 앱 전용 프로필, 한 번에 하나), `app/core/hwp.py`(모드 고르기·암호 확인·미리보기·한컴 COM·Java 도구).
  한글 기본 모드: HWP→HWPX·TXT는 `vendor/hwp2hwpx`(scripts/build_hwp2hwpx.py 로 소스에서 빌드한 jar, 커밋함), PDF·DOCX는 LibreOffice + H2Orestart.
  문서 엔진(Java·LibreOffice·H2Orestart)은 처음 쓸 때 받는다(`updater.install_on_demand`, 화면은 `EngineGate`). 도구는 `needed_engines(options)`로 필요한 엔진을 알려 줄 수 있다.
  Java·msiexec 에는 한글·이모지 경로가 깨지므로 영문 임시 경로나 짧은 경로(8.3)로 넘긴다.
- 2차 도구가 쓰는 모듈:
  `app/core/capture.py`(mss 화면 찍기, 창 목록, 영역 고르기 창, 클립보드 CF_DIB, 단축키 Ctrl+Alt+S는 설정에서 켤 때만),
  `app/core/alz.py`(ALZ를 파이썬으로 직접 풂: 분할·ZipCrypto·CRC 확인·경로 탈출 막기, bzip2 고압축은 안내만),
  `app/core/organize.py`(사진 날짜별 정리 + 기록 파일로 되돌리기), `app/core/speech.py`(faster-whisper, FFmpeg로 16kHz 디코드, 낱말 시간으로 자막 길이 나눔),
  `app/core/instance.py`(하나만 실행: 뮤텍스 + 127.0.0.1 비밀값, 탐색기 메뉴 `--open` 경로를 켜진 창으로 넘김).
  AI 모델(model_isnet 배경 지우기, model_whisper 음성 인식)은 문서 엔진처럼 처음 쓸 때 받고(`updater.ON_DEMAND`), 설정에서 지울 수 있다.
  압축: ZIP 풀기는 파이썬 zipfile(이름 CP949 대비), 나머지는 7-Zip 전체판(`engines/7zip/7z.exe`). 7-Zip 스위치는 `--` 앞에 둔다. 7-Zip ZIP은 한글 암호를 못 받고 큰따옴표는 명령줄에서 깨진다: 매니페스트 글자 칸의 `strip`·`ascii_when`으로 화면에서 아예 입력되지 않게 거른다(백엔드는 안전망으로 password_chars).
  Ghostscript·LibreOffice는 VC++ 런타임이 필요해서 옆에 복사한다(build.ps1, `vendor/vcruntime`, `updater.copy_vc_runtime`).
- 3차 도구가 쓰는 모듈:
  `app/core/textenc.py`(인코딩 알아내기·깨진 한글 되살리기, 글자 수 세기도 씀), `app/core/diff.py`(글 줄·글자 비교, 엑셀 시트·칸 비교 + 행 짝짓기),
  `app/core/uninstall.py`(프로그램 강제 제거: 지우기 직전에 다시 찾은 항목만, 뿌리 폴더·정션·다른 프로그램 폴더 막기, 휴지통·.reg 백업, 관리자 권한은 `--uninstall-helper` + 계획 파일 SHA-256. 시험은 `MINIHEAVEN_UNINSTALL_TEST_PREFIX` 로 가짜 프로그램만),
  `app/core/recorder.py`·`recbar.py`(화면 녹화: ddagrab·gfxcapture + 그래픽카드 인코더, 막대는 캡처에서 빠짐, Ctrl+Alt+R),
  `app/core/separate.py`(보컬 분리: UVR MDX-Net ONNX, numpy STFT. 모델 model_mdx 는 처음 쓸 때 받음).
  `app/core/supertonic.py`(기본 목소리: Supertonic 3 ONNX, 공식 supertonic 1.3.1(MIT) 추론을 옮김, 모델 OpenRAIL-M 은 model_supertonic 으로 처음 쓸 때 받음), `app/core/tts.py`(윈도우 음성 System.Speech, PowerShell), `app/core/voice.py`(RVC 목소리 바꾸기: PyTorch 없이 onnxruntime + numpy. .pth·.bin 은 텐서만 허용하는 제한된 pickle 읽기 `_SafeUnpickler`, 모델은 `vendor/rvc` 의 '구조 틀'(가중치 없는 ONNX + 이름표)에 가중치를 채워 씀), `app/core/voicemodels.py`(사용자 모델 보관함 %APPDATA%\MiniHeaven\voice-models).
  구조 틀은 `scripts/build_rvc_templates.py`(PyTorch 가 있는 따로 된 환경에서 한 번, RVC 2.2.231006 코드)로 만들고 PyTorch 출력과 비교해 확인한다. 지금 틀: hubert768, rvc_v2_32000_f0. 공식 부품(model_rvc: hubert_base·rmvpe.onnx, lj1995 MIT)은 처음 쓸 때 받는다.
  사용자 보이스 모델·예시 음성은 `user-models/`(git 제외)에 둔다. 저장소에 .pth 를 넣지 않는다(시험용 tiny_torch.pth 만 예외).
  화면에서 바로 계산하는 도구는 매니페스트 `instant`, 실행 버튼 글자는 `run_label`.
- 배포: `scripts/build.ps1`(화면 빌드 → 테스트 → PyInstaller onedir `packaging/mini-heaven.spec` → 동봉 엔진 FFmpeg·yt-dlp·Deno·7-Zip·Ghostscript → Inno Setup `packaging/installer.iss`).
  도구는 실행 중 파일에서 불러오므로 도구가 쓰는 라이브러리는 spec의 hiddenimports에 넣는다. 설치본 점검은 `--selftest`(app/selftest.py).
  설치 창은 `WizardStyle=modern dynamic windows11`(윈도우 밝기 따라감), 그림은 `scripts/make_installer_art.py` → `packaging/art/`(캐릭터·테마 색, 캐릭터를 바꾸면 다시 실행).
- 창 틀은 윈도우 기본 틀(끌기·스냅·최대화 그대로). 제목 줄 색만 `app/core/titlebar.py`(DWM)로 테마에 맞춘다(화면이 테마 바꿀 때 `api.set_titlebar`).
  PowerShell 5.1 스크립트(.ps1)는 BOM 있는 UTF-8로 저장한다(아니면 한글이 깨진다).
- 도구 전용 옵션 화면: `ui/src/tools/<tool_id>/Options.tsx` → `ui/src/tools/index.ts`에 등록. 나머지는 매니페스트 options로 자동(`when`으로 조건부 표시).
- 사용 설명서: 글은 `guide/guide.md`(사용자가 직접 고침, 쓰는 법은 파일 맨 위) + 그림 `guide/img`. `app/core/guide.py` 가 나눠 화면(`GuideView.tsx`)과 한 파일 HTML 문서(`scripts/make_guide_doc.py`, 설치본·시작 메뉴)를 만든다. 글을 TS 에 넣지 않는다. 그림 다시 찍기 `scripts/make_guide_shots.py`.
- 설정: `%APPDATA%\MiniHeaven\settings.json` (테스트는 `MINIHEAVEN_HOME` 환경 변수로 바꿈).
- 개발 단계: 0~4단계가 1차(도구 13개 + 설치 파일), 5단계 2차 도구(18개), 6단계 3차 도구. 지금 어디까지 했는지는 README의 "진행 상황".

## 규칙

- 원본 파일은 절대 수정·삭제하지 않는다. 결과는 항상 새 파일. 도구는 `ctx.new_output()`이 준 임시 경로에만 쓰고, 작업이 성공해야 최종 이름으로 바뀐다(실패·취소 시 자동 삭제).
- 화면 코드에 색·글꼴·그림 경로를 직접 쓰지 않는다. 테마 토큰(CSS 변수 `--mh-*`, `themes/*.json`)만 쓴다. 캐릭터 그림은 `assets/character/`에서 파일 이름(face, hello, idle, working, done, fail)으로 찾고 SVG와 PNG(`이름.png`, `이름@2x.png`)를 모두 지원한다(외주 그림으로 교체할 수 있게). `tests/test_ui_rules.py`가 검사한다.
- 사용자에게 보이는 모든 문구는 한국어, 짧고 평범한 존댓말. 문구는 `ui/src/i18n/ko.json`에 모은다. 백엔드는 문구 대신 코드(`error.code`, `message.code`)를 보내고 화면이 ko.json에서 찾는다. 도구 이름·옵션 이름은 매니페스트의 `name`/`label`.
- 외부 엔진(FFmpeg, yt-dlp 등)은 `app/core/engines.py`를 통해서만 부른다. 경로 하드코딩 금지.
- 테마 대비: 글자와 배경은 모든 색 테마 × 밝기 × 강조색 조합에서 4.5:1 이상. 모든 조합의 색 짝은 `tests/test_theme_contrast.py`가 창 없이 한 번에 잰다
  (새 글자·배경 짝을 쓰면 `pairs()`에 더할 것). 실제 창 검사(`tests/e2e`)는 대표 테마만: 밝기마다 기본 테마 + 대비 여유가 가장 적은 테마(`hardest_combos()`).
  색 테마는 `themes/palettes.json`(직접 고치지 말고 `scripts/make_themes.py` 의 씨앗 색을 고쳐 다시 만듦), 글꼴 조합은 `themes/fonts.json` + `ui/fonts/<id>/font.css`(라이선스 `ui/fonts/LICENSES.md`). 앱 밖 창(캡처·녹화 막대)은 기본 테마 `light/dark/accents.json` 을 쓴다.
  글꼴이 넓어도 화면이 넘치지 않게(가장 작은 창 940×640, 설정 화면 × 글꼴 전부, 도구 화면 전부 × 창에서 재 본 가장 넓은 글꼴): `tests/e2e/test_window.py::test_fonts_do_not_break_layout` + `tests/e2e/overflow_audit.js`. 일부러 가로로 미는 영역은 `data-hscroll`.
- 도구를 추가하면 `tests/fixtures`의 샘플로 실제 변환 테스트를 함께 추가하고, 모든 테스트를 통과시킨 뒤 커밋한다.
- 한 단계가 끝나면 완료 기준을 하나씩 확인해 보고하고 멈춘다. 다음 단계는 요청받았을 때만 시작한다.

## 명령

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt   # 처음 한 번
cd ui; npm install; npm run build; cd ..                          # 화면 빌드
.\.venv\Scripts\python -m app.main                                # 실행 (빌드된 화면)
.\.venv\Scripts\python -m app.main --dev                          # 실행 (npm run dev 화면, 고치면 바로 반영)
.\.venv\Scripts\python -m pytest                                  # 테스트 (실제 창 테스트 포함: -m "not e2e"로 뺄 수 있음)
powershell -ExecutionPolicy Bypass -File scripts\test.ps1         # 전체 테스트를 나눠 빨리(창 없는 건 3갈래 동시, 실제 창은 따로). -Quick 은 창 없는 것만
.\.venv\Scripts\python -m pytest -m network                       # 인터넷에서 실제로 받아 보는 테스트(유튜브, 엔진 업데이트)
.\.venv\Scripts\python scripts\fetch_engines.py                   # 외부 엔진 받기 (engines\, git 제외)
.\.venv\Scripts\python scripts\make_doc_fixtures.py               # 문서 샘플 다시 만들기 (tests\fixtures\docs)
.\.venv\Scripts\python scripts\make_fixtures.py                   # 미디어 샘플 다시 만들기 (tests\fixtures\media)
```
