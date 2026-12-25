# -*- coding: utf-8 -*-
"""回归：独立版控件边界、退出清理、录音前提示等待。"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "addon" / "globalPlugins" / "aleAI"))
sys.path.insert(0, str(ROOT / "standalone" / "app"))

import tree  # noqa: E402


class _Rect:
    def __init__(self, left: int, top: int, width: int, height: int) -> None:
        self.left = left
        self.top = top
        self.width = width
        self.height = height
        self.right = left + width
        self.bottom = top + height


def test_tree_bounds_need_location_attributes() -> None:
    node = SimpleNamespace(location=_Rect(100, 200, 800, 600))
    assert tree.bounds(node) == [100, 200, 800, 600]
    plain = SimpleNamespace(location=(100, 200, 800, 600))
    assert tree.bounds(plain) is None
    print("控件边界属性 OK")


def test_a11y_location_exposes_edges() -> None:
    src = (ROOT / "standalone" / "app" / "a11y.py").read_text(encoding="utf-8")
    assert "class Rect:" in src
    assert "return Rect(" in src
    assert "self.right = self.left + self.width" in src
    print("UIA location 形状 OK")


def test_standalone_exit_terminates_plugin() -> None:
    src = (ROOT / "standalone" / "app" / "main.py").read_text(encoding="utf-8")
    cleanup = src.split("def cleanup()", 1)[1].split("try:", 1)[0]
    assert "plugin.terminate()" in cleanup
    print("退出时调用 terminate OK")


def test_wait_until_done_waits_for_speech_to_start() -> None:
    import speech

    speaker = speech.Speaker.__new__(speech.Speaker)
    speaker.enabled = True
    speaker.speaking = False
    speaker._ready = threading.Event()
    speaker._ready.set()
    speaker._ensure = lambda: True

    class _Voice:
        def WaitUntilDone(self, _ms: int) -> None:
            deadline = time.monotonic() + 1.0
            while speaker.speaking and time.monotonic() < deadline:
                time.sleep(0.01)

    speaker._voice = _Voice()

    def _start_later() -> None:
        time.sleep(0.15)
        speaker.speaking = True
        time.sleep(0.1)
        speaker.speaking = False

    threading.Thread(target=_start_later, daemon=True).start()
    started = time.monotonic()
    speaker.wait_until_done(1500)
    elapsed = time.monotonic() - started
    assert elapsed >= 0.2, elapsed
    print("录音前等待提示开始 OK：%.2f 秒" % elapsed)


if __name__ == "__main__":
    test_tree_bounds_need_location_attributes()
    test_a11y_location_exposes_edges()
    test_standalone_exit_terminates_plugin()
    test_wait_until_done_waits_for_speech_to_start()
    print("ALL OK")
