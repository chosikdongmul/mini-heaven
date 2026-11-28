"""설치본(PyInstaller) 시작점. 창 프로그램이라 콘솔이 없으므로 출력은 로그 파일로 보낸다."""

import sys


def _log_to_file() -> None:
    if sys.stdout is not None and sys.stderr is not None:
        return
    from app.core import paths

    folder = paths.data_dir() / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    log = open(folder / "app.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115 — 앱이 끝날 때까지 연다
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


if __name__ == "__main__":
    _log_to_file()
    from app.main import main

    main()
