<img src="assets/brand/maker.svg" width="72" alt="">

# 미니프로그램천국

자주 쓰는 작은 도구 40여 개를 한곳에 모은 Windows 앱. 파일을 창에 끌어다 놓으면 쓸 수 있는 도구를 알려 준다.
파일은 PC 밖으로 나가지 않는다(AI 기능도 내 PC 안에서 돈다). 만든 사람: [chosikdongmul](https://github.com/chosikdongmul) — [Darkroom](https://github.com/chosikdongmul/darkroom) 과 같은 사람.

## 설치

[Releases](https://github.com/chosikdongmul/mini-heaven/releases)에서 `MiniHeaven-Setup-<버전>.exe` 를 받아 실행한다.
관리자 권한 없이 현재 사용자에게 설치된다(Windows 10·11, 64비트). AI 모델·문서 엔진은 처음 쓸 때 한 번만 받는다.

## 할 수 있는 것

- **다운로드**: 유튜브 등 영상·음원(MP4·MP3·M4A), 재생목록, 실시간 방송 지금부터 녹화
- **영상·소리**: 자르기·이어붙이기·형식 변환·영상 편집(한 번에 여러 편집)·용량 줄이기·GIF, 볼륨·음량 맞추기·페이드·잡음 줄이기, 보컬 분리(MR)
- **문서**: PDF 편집·압축·서명·도장·암호, 문서 ↔ PDF, 한글(HWP) 변환
- **이미지·화면**: 형식 변환(HEIC·DICOM)·용량 줄이기·배경 지우기·워터마크·모자이크, 화면 캡처(표시·지난 캡처), 화면 녹화
- **음성·자막**: 자막 자동 생성·받아쓰기(말한 사람 나누기), 음성 읽기(자연스러운 한국어 목소리)
- **파일·기타**: 압축·풀기, 이름 일괄 변경, 사진 날짜별 정리, 파일 비교, 맞춤법 교정, 계산기, 단위 변환, QR, 글자 수 세기, 인코딩 고치기, 프로그램 강제 제거
- 색 테마·글꼴 고르기, 라이트·다크

## 사용 설명서

앱 왼쪽 메뉴 **사용 설명서**에서 보고, 같은 내용을 **문서로 보기**(그림까지 담은 HTML 한 파일)로 열거나 남에게 보낼 수 있다.
설치하면 시작 메뉴에 '미니프로그램천국 사용 설명서'도 생긴다.

- **글 고치기**: [`guide/guide.md`](guide/guide.md) 를 메모장으로 열어 고친다(쓰는 법은 파일 맨 위 안내). 그림은 `guide/img`.
- 개발 실행 중이면 설명서를 다시 열면 바로 바뀐다. 설치 파일에 넣으려면 `scripts\build.ps1` 만 다시 실행한다.
- 문서만 따로 만들기: `.\.venv\Scripts\python scripts\make_guide_doc.py` → `guide\사용 설명서.html`
- 앱 화면이 바뀌어 그림을 다시 찍을 때: `.\.venv\Scripts\python scripts\make_guide_shots.py`

## 직접 빌드하기

기획서: `docs/plan.md`, 규칙: `CLAUDE.md`.

### 실행

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
cd ui; npm install; npm run build; cd ..
.\.venv\Scripts\python scripts\fetch_engines.py
.\.venv\Scripts\python -m app.main
```

### 설치 파일 만들기

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

결과는 `dist\MiniHeaven-Setup-<버전>.exe`와 `dist\설치 안내.txt`. 관리자 권한 없이 현재 사용자에게 설치된다.
설치본 점검: `MiniHeaven.exe --selftest <저장소>\tests\fixtures <결과.json> [--network]` (1차 도구 13개를 창 없이 돌려 봄)

## 진행 상황

- [x] 0단계 뼈대: 창, 홈·왼쪽 메뉴(카테고리 8개), 도구 플러그인 로딩, 작업 큐(동시 2개)와 작업 목록, 라이트·다크·강조색 5개, 임시 캐릭터 SVG 6장, 끌어다 놓기 추천, 엔진 다운로드 스크립트, 시험 도구
- [x] 1단계 영상·오디오 1차: 자르기(플레이어·타임라인·여러 구간), 이어붙이기(순서 바꾸기, 크기 맞춤), 형식 변환(소리만 뽑기), 볼륨 조절(미리 듣기), 음량 맞추기(-14/-23 LUFS)
- [x] 2단계 다운로드 + 엔진 업데이트: 링크 정보 미리 보기, MP4(화질 선택)·MP3·M4A, 재생목록, 자막·썸네일, 복사한 링크 제안, 처음 한 번 권리 안내, 실패하면 엔진 업데이트 후 다시 받기, 설정의 엔진 업데이트(yt-dlp·Deno)
- [x] 3단계 문서 1차: PDF 편집(합치기·나누기·쪽 빼기·돌리기·순서, 썸네일 끌기), 문서 → PDF(LibreOffice), PDF → DOCX·JPG·PNG·TXT, 한글 변환(한컴 있으면 고품질 모드, 없으면 기본 모드 + 변환 전후 비교), 문서 엔진은 처음 쓸 때 받기, 암호 걸린 파일은 이유 안내
- [x] 4단계 이미지·파일 1차 + 첫 배포: 이미지 형식 변환(아이폰 HEIC), 용량·크기 줄이기(긴 변·비율·목표 용량), 이름 일괄 변경(미리보기·되돌리기), 설치 파일(PyInstaller + Inno Setup)
- [x] 5단계 2차 도구(18개): 영상 압축(카톡·메일 용량 맞춤)·GIF·회전/속도/세로 자르기, 페이드, 잡음 줄이기, PDF 압축·서명/암호, 사진 → PDF, 사진 위치 정보 지우기, 워터마크·모자이크, 배경 지우기(AI), 화면 캡처(표시·단축키), 압축/풀기(ZIP·7Z·ALZ, 한글 이름), 사진 날짜별 정리, QR 만들기·읽기, 글자 수 세기, 자막 자동 생성(편집)·받아쓰기(AI), 탐색기 오른쪽 클릭 메뉴
- [x] 6단계 3차 도구(사용자와 범위 조정, 2026-11-26). 뺀 것: 자막 입히기, 증명사진, 화질 올리기, 글자 인식, 중복 파일 찾기
  - [x] 단위 변환(길이·무게·넓이·부피·온도·시간·속도·데이터, 평·근·돈), 인코딩 고치기(깨진 한글 되살리기, 엑셀용 CSV), 파일 비교(TXT·엑셀), 프로그램 강제 제거(휴지통·.reg 백업), 화면 녹화(그래픽카드, CPU 약 1%), 보컬 분리(MR, AI)
  - [x] 음성 읽기(TTS): 자연스러운 한국어 목소리 10개(Supertonic 3, 내 PC 안에서)나 윈도우 목소리로 읽고, 넣어 둔 RVC 보이스 모델(.pth)이 있으면 그 목소리로 바꿈(PyTorch 없이, 음높이 ±12반음, 인덱스로 발음·음색 반영)
- [x] 색 테마·글꼴 고르기(Darkroom 과 맞춤): 색 테마 17가지(기본 + Darkroom 필름 테마 16가지, 모두 라이트·다크, `scripts/make_themes.py` 가 대비를 맞춰 `themes/palettes.json` 생성), 강조색 '테마 색' + 5가지, 글꼴 조합 5가지(`themes/fonts.json`, 글꼴 파일·라이선스 `ui/fonts/`), 설정에서 실제 화면 같은 미리보기 카드로 고름
