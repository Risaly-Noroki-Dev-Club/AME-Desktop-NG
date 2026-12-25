# -*- coding: utf-8 -*-
"""把 NVDA 的 decide_handleRawKey 回调接到系统键盘钩子上。

插件在加载时会注册 ``_esc_decider``：窗口在前台或任务进行中时吞掉 Esc，
用来停止当前操作。独立版的兼容层只把回调记进列表，以前没有任何地方调用，
所以对话窗不在前台时按 Esc 停不了任务。

低级键盘钩子必须装在带消息循环的线程上，回调里只做判断，真正的停止动作
仍由插件通过 ``core.callLater`` 丢回主线程。
"""

from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Callable, Iterable

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x00000010
HC_ACTION = 0

log = logging.getLogger("AleAI")

_HOOK = None
_PROC = None
_THREAD: threading.Thread | None = None
_TID = 0
_READY = threading.Event()
_STOPPING = False


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


# Linux 上跑单元测试时没有 WINFUNCTYPE，钩子本身只在 Windows 启动。
_CALLBACK_FACTORY = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
LowLevelKeyboardProc = _CALLBACK_FACTORY(
    ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
)


def should_swallow(
    callbacks: Iterable[Callable[..., bool]],
    vk_code: int,
    pressed: bool,
    injected: bool,
) -> bool:
    """任一回调返回 False 就吞掉这次按键，和 NVDA 的 decide 扩展点一致。"""
    swallow = False
    for callback in list(callbacks):
        try:
            if callback(vkCode=vk_code, pressed=pressed, injected=injected) is False:
                swallow = True
        except Exception:  # noqa: BLE001
            log.exception("原始按键回调失败")
    return swallow


def start(callbacks: Callable[[], Iterable[Callable[..., bool]]]) -> None:
    """启动钩子线程。``callbacks`` 每次按键时返回当前已注册的回调。"""
    global _THREAD, _STOPPING
    if _THREAD is not None and _THREAD.is_alive():
        return
    _STOPPING = False
    _READY.clear()
    _THREAD = threading.Thread(
        target=_run, args=(callbacks,), name="aleai-rawkeys", daemon=True
    )
    _THREAD.start()
    if not _READY.wait(3.0):
        log.error("原始按键钩子没有按时启动")


def stop() -> None:
    global _THREAD, _STOPPING
    _STOPPING = True
    tid = _TID
    if tid:
        try:
            ctypes.windll.user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        except Exception:  # noqa: BLE001
            pass
    thread = _THREAD
    if thread is not None:
        thread.join(timeout=2.0)
    _THREAD = None


def _run(callbacks: Callable[[], Iterable[Callable[..., bool]]]) -> None:
    global _HOOK, _PROC, _TID
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.CallNextHookEx.argtypes = [
        wintypes.HHOOK,
        ctypes.c_int,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.SetWindowsHookExW.argtypes = [
        ctypes.c_int,
        LowLevelKeyboardProc,
        wintypes.HINSTANCE,
        wintypes.DWORD,
    ]

    def _hook(n_code: int, w_param: int, l_param: int) -> int:
        if n_code == HC_ACTION and w_param in (
            WM_KEYDOWN,
            WM_KEYUP,
            WM_SYSKEYDOWN,
            WM_SYSKEYUP,
        ):
            info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            pressed = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
            injected = bool(info.flags & LLKHF_INJECTED)
            try:
                current = callbacks()
            except Exception:  # noqa: BLE001
                current = ()
            if should_swallow(current, int(info.vkCode), pressed, injected):
                return 1
        return int(user32.CallNextHookEx(_HOOK, n_code, w_param, l_param) or 0)

    msg = wintypes.MSG()
    user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
    _TID = int(kernel32.GetCurrentThreadId())
    _PROC = LowLevelKeyboardProc(_hook)
    _HOOK = user32.SetWindowsHookExW(WH_KEYBOARD_LL, _PROC, None, 0)
    if not _HOOK:
        log.error("安装键盘钩子失败，错误码 %s", int(kernel32.GetLastError()))
        _READY.set()
        return
    log.info("已安装原始按键钩子，Esc 可以停止当前任务")
    _READY.set()
    while not _STOPPING:
        result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
        if result in (0, -1):
            break
    try:
        user32.UnhookWindowsHookEx(_HOOK)
    except Exception:  # noqa: BLE001
        pass
    _HOOK = None
    _PROC = None
