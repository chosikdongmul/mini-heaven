# 내장 글꼴 라이선스

미니프로그램천국에 들어 있는 글꼴은 모두 **SIL Open Font License 1.1**입니다. 앱에 포함해 배포할 수 있고, 글꼴 자체를 따로 팔 수는 없습니다.
라이선스 전문은 같은 폴더의 `OFL.txt`입니다. 각 서체의 저작권은 아래 제작자에게 있습니다.

| 조합 (`ui/fonts/<key>`) | 서체 | 저작권 | 출처 |
|---|---|---|---|
| `pretendard` (기본, npm `pretendard`) | Pretendard Variable v1.3.9 | Copyright (c) 2021, Kil Hyung-jin, with Reserved Font Name Pretendard | github.com/orioncactus/pretendard |
| `lab` | IBM Plex Sans KR, IBM Plex Mono | Copyright © 2017 IBM Corp. with Reserved Font Name "Plex" | github.com/IBM/plex |
| `engraved` | Gothic A1 | Copyright 2015 The Gothic A1 Project Authors | Google Fonts |
| `engraved` | Space Grotesk | Copyright 2020 The Space Grotesk Project Authors | github.com/floriankarsten/space-grotesk |
| `magazine` | Gowun Batang | Copyright 2021 The Gowun Batang Project Authors | github.com/yangheeryu/Gowun-Batang |
| `magazine` | Fraunces | Copyright 2020 The Fraunces Project Authors | github.com/undercasetype/Fraunces |
| `gallery` | Hahmlet | Copyright 2021 The Hahmlet Project Authors | github.com/hyper-type/hahmlet |
| `gallery` | Instrument Serif | Copyright 2022 The Instrument Serif Project Authors | github.com/Instrument/instrument-serif |

`lab`·`engraved`·`magazine`·`gallery` 는 Darkroom(같은 사람이 만든 위젯 앱) `sdk/fonts/packs` 에서 그대로 가져왔습니다.
Google Fonts css2 API가 나눠 주는 글자 범위별 조각(woff2, `unicode-range`)이라 화면에 실제로 쓰인 글자 조각만 읽습니다.
`font.css` 의 주소만 같은 폴더(`./`)로 바꿨습니다. Darkroom 의 `letterpress`(송명)·`credits`(나눔명조)는 작은 글자에서 읽기 어렵거나 커서 넣지 않았습니다.
