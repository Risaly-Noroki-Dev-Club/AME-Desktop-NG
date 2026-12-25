# -*- coding: utf-8 -*-
"""单元测试：独立版原始按键分发。

插件注册的 Esc 判断只有在回调被真正调用、并且返回 False 时才会吞键。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "standalone" / "app"))

import rawkeys  # noqa: E402


def test_swallow_when_callback_returns_false() -> None:
    seen: list[tuple[int, bool, bool]] = []

    def decider(vkCode=None, pressed=True, injected=False, **_kw):
        seen.append((int(vkCode), bool(pressed), bool(injected)))
        return not (pressed and vkCode == 0x1B and not injected)

    assert rawkeys.should_swallow([decider], 0x1B, True, False) is True
    assert rawkeys.should_swallow([decider], 0x1B, True, True) is False
    assert rawkeys.should_swallow([decider], 0x41, True, False) is False
    assert seen[0] == (0x1B, True, False)
    print("原始按键分发 OK")


def test_callback_error_does_not_swallow() -> None:
    def boom(**_kw):
        raise RuntimeError("callback failed")

    assert rawkeys.should_swallow([boom], 0x1B, True, False) is False
    print("回调异常时放行 OK")


if __name__ == "__main__":
    test_swallow_when_callback_returns_false()
    test_callback_error_does_not_swallow()
    print("ALL OK")
