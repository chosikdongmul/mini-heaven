"""창 제목 줄 색(윈도우 11 DWM)."""

import pytest

from app.core import titlebar


def test_colorref_is_bgr():
    assert titlebar.colorref("#112233") == 0x332211
    with pytest.raises(ValueError):
        titlebar.colorref("red")


def test_no_window_is_fine():
    assert titlebar.own_windows("없는 창 제목 🙂") == []
