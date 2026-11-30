"""사용 설명서 글(guide/guide.md)과 그림(guide/img)으로 한 파일짜리 문서(HTML)를 만든다.

    .venv\\Scripts\\python scripts\\make_guide_doc.py [저장할 파일]

저장할 파일을 주지 않으면 guide\\사용 설명서.html. 더블클릭하면 브라우저로 열리고, 그대로 남에게 보내도 된다.
scripts\\build.ps1 이 설치본 폴더에도 만들어 넣는다(시작 메뉴 '미니프로그램천국 사용 설명서').
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core import guide  # noqa: E402
from app.core.registry import Registry  # noqa: E402


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else guide.guide_dir() / guide.DOC_NAME
    g = guide.load(Registry().manifests())
    if g is None:
        print("guide\\guide.md 가 없어요")
        return 1
    for p in g["problems"]:
        print(f"고칠 곳: {p['line']}번째 줄 {p['code']} {p['name']}")
    guide.write_html(target, Registry().manifests())
    print(f"만들었어요: {target} ({target.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
