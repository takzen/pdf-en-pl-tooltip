"""A thin ctypes layer over the Win32 API: cursor, windows/processes, DPI, monitors,
screen capture, sending Ctrl+C and the clipboard (with save/restore).
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
import winreg
from ctypes import wintypes as wt

from PIL import Image

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
try:
    shcore = ctypes.WinDLL("shcore")
except OSError:  # older Windows versions
    shcore = None

# --- signatures (they matter on 64-bit: handles are pointers) ----------------
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
user32.MonitorFromPoint.restype = wt.HMONITOR
user32.GetDC.argtypes = [wt.HWND]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetDoubleClickTime.restype = wt.UINT
user32.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t]
user32.GetParent.argtypes = [wt.HWND]
user32.GetParent.restype = wt.HWND
user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wt.LONG
user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, wt.LONG]
user32.SetWindowLongW.restype = wt.LONG
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wt.UINT]

user32.OpenClipboard.argtypes = [wt.HWND]
user32.GetClipboardData.argtypes = [wt.UINT]
user32.GetClipboardData.restype = wt.HANDLE
user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
user32.SetClipboardData.restype = wt.HANDLE
user32.EnumClipboardFormats.argtypes = [wt.UINT]
user32.EnumClipboardFormats.restype = wt.UINT
user32.IsClipboardFormatAvailable.argtypes = [wt.UINT]
user32.GetClipboardSequenceNumber.restype = wt.DWORD
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND

kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
kernel32.GlobalLock.restype = wt.LPVOID
kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
kernel32.GlobalSize.argtypes = [wt.HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wt.HGLOBAL
kernel32.GlobalFree.argtypes = [wt.HGLOBAL]
kernel32.GlobalFree.restype = wt.HGLOBAL
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR,
                                                ctypes.POINTER(wt.DWORD)]
kernel32.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.OpenMutexW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
kernel32.OpenMutexW.restype = wt.HANDLE
kernel32.CreateEventW.argtypes = [wt.LPVOID, wt.BOOL, wt.BOOL, wt.LPCWSTR]
kernel32.CreateEventW.restype = wt.HANDLE
kernel32.SetEvent.argtypes = [wt.HANDLE]
kernel32.ResetEvent.argtypes = [wt.HANDLE]
kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.WaitForSingleObject.restype = wt.DWORD

gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD]
gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, wt.LPVOID,
                            wt.LPVOID, wt.UINT]
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]

if shcore is not None:
    try:
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.HRESULT
    except AttributeError:
        pass
    try:
        shcore.GetDpiForMonitor.argtypes = [
            wt.HMONITOR, ctypes.c_int, ctypes.POINTER(wt.UINT), ctypes.POINTER(wt.UINT),
        ]
        shcore.GetDpiForMonitor.restype = ctypes.HRESULT
    except AttributeError:
        pass

VK_LBUTTON, VK_SHIFT, VK_CONTROL, VK_MENU, VK_ESCAPE, VK_LWIN, VK_RWIN = (
    0x01, 0x10, 0x11, 0x12, 0x1B, 0x5B, 0x5C)
CF_UNICODETEXT = 13


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


user32.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.POINTER(MONITORINFO)]


# --- process / DPI -----------------------------------------------------------
def set_dpi_aware() -> None:
    """Makes cursor, capture and Tk window coordinates use physical pixels."""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [wt.HANDLE]
        if user32.SetProcessDpiAwarenessContext(wt.HANDLE(-4)):  # PER_MONITOR_AWARE_V2
            return
    except AttributeError:
        pass
    try:
        if shcore is not None:
            shcore.SetProcessDpiAwareness(2)
            return
    except OSError:
        pass
    user32.SetProcessDPIAware()


def single_instance(name: str) -> bool:
    """True if this is the only running instance (the mutex handle is kept until exit)."""
    global _mutex
    _mutex = kernel32.CreateMutexW(None, False, name)
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


_mutex = None


def instance_running(name: str) -> bool:
    """Whether another instance's mutex exists (without creating it)."""
    h = kernel32.OpenMutexW(0x00100000, False, name)  # SYNCHRONIZE
    if h:
        kernel32.CloseHandle(h)
        return True
    return False


class NamedEvent:
    """An event visible across processes (e.g. "please quit" for the running instance)."""

    def __init__(self, name: str) -> None:
        self.handle = kernel32.CreateEventW(None, True, False, name)  # manual-reset

    def set(self) -> None:
        kernel32.SetEvent(self.handle)

    def reset(self) -> None:
        kernel32.ResetEvent(self.handle)

    def wait(self, timeout_ms: int = 0xFFFFFFFF) -> bool:
        return kernel32.WaitForSingleObject(self.handle, timeout_ms) == 0


# --- cursor, keys, windows ---------------------------------------------------
def cursor_pos() -> tuple[int, int]:
    p = wt.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def key_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def any_modifier_down() -> bool:
    return any(key_down(v) for v in (VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN))


def double_click_time() -> float:
    return user32.GetDoubleClickTime() / 1000.0


def root_window_at(x: int, y: int):
    hwnd = user32.WindowFromPoint(wt.POINT(x, y))
    return user32.GetAncestor(hwnd, 2) if hwnd else None  # GA_ROOT


def is_in_client_area(hwnd, x: int, y: int) -> bool:
    """True if screen coordinates (x, y) lie inside the window's client rectangle
    (excludes title bar, window borders, and non-client chrome)."""
    if not hwnd:
        return False
    rect = wt.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return True
    tl = wt.POINT(rect.left, rect.top)
    br = wt.POINT(rect.right, rect.bottom)
    if not (user32.ClientToScreen(hwnd, ctypes.byref(tl))
            and user32.ClientToScreen(hwnd, ctypes.byref(br))):
        return True
    return tl.x <= x < br.x and tl.y <= y < br.y


def foreground_window():
    return user32.GetForegroundWindow()


_PID_TTL = 15.0  # seconds; avoids stale entries when Windows reuses PIDs
_pid_lock = threading.Lock()
_pid_names: dict[int, tuple[str, float]] = {}


def window_process(hwnd) -> str:
    """Executable name of the window's owner, lower-cased (e.g. 'pdfxcview.exe')."""
    if not hwnd:
        return ""
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    pid = pid.value
    if not pid:
        return ""
    now = time.monotonic()
    with _pid_lock:
        cached = _pid_names.get(pid)
        if cached is not None and now - cached[1] < _PID_TTL:
            return cached[0]
    name = ""
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if h:
        try:
            size = wt.DWORD(1024)
            buf = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                name = os.path.basename(buf.value).lower()
        finally:
            kernel32.CloseHandle(h)
    if name:
        with _pid_lock:
            if len(_pid_names) > 512:
                _pid_names.clear()
            _pid_names[pid] = (name, now)
    return name


# --- monitors ----------------------------------------------------------------
def monitor_scale(x: int, y: int) -> float:
    """DPI scale of the monitor under the point (1.0 = 96 DPI)."""
    if shcore is None:
        return 1.0
    mon = user32.MonitorFromPoint(wt.POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
    dx, dy = wt.UINT(), wt.UINT()
    try:
        if shcore.GetDpiForMonitor(mon, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0:
            return dx.value / 96.0
    except OSError:
        pass
    return 1.0


def work_area(x: int, y: int) -> tuple[int, int, int, int]:
    """Work area (excluding the taskbar) of the monitor under the point: left, top, right, bottom."""
    mon = user32.MonitorFromPoint(wt.POINT(x, y), 2)
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcWork
    return r.left, r.top, r.right, r.bottom


def primary_work_area() -> tuple[int, int, int, int]:
    mon = user32.MonitorFromPoint(wt.POINT(0, 0), 1)  # MONITOR_DEFAULTTOPRIMARY
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcWork
    return r.left, r.top, r.right, r.bottom


def virtual_screen() -> tuple[int, int, int, int]:
    left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    return left, top, left + user32.GetSystemMetrics(78), top + user32.GetSystemMetrics(79)


# --- screen capture ----------------------------------------------------------
class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


def capture(left: int, top: int, width: int, height: int) -> Image.Image:
    """Captures a rectangle of the screen (physical pixels, screen coordinates)."""
    hdc = user32.GetDC(None)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, width, height)
    old = gdi32.SelectObject(mem, bmp)
    try:
        gdi32.BitBlt(mem, 0, 0, width, height, hdc, left, top, 0x00CC0020)  # SRCCOPY
        bih = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32, 0,
                               0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(width * height * 4)
        gdi32.GetDIBits(mem, bmp, 0, height, buf, ctypes.byref(bih), 0)
    finally:
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, hdc)
    return Image.frombuffer("RGB", (width, height), buf.raw, "raw", "BGRX", 0, 1)


# --- popup window: never activated -------------------------------------------
def make_noactivate(tk_window_id: int) -> int:
    """The popup never takes focus from the PDF viewer (so the selection stays), has no
    taskbar button, and gets rounded corners on Windows 11."""
    hwnd = user32.GetParent(tk_window_id) or tk_window_id
    ex = user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
    ex |= 0x08000000 | 0x00000080 | 0x00000008  # NOACTIVATE | TOOLWINDOW | TOPMOST
    user32.SetWindowLongW(hwnd, -20, ex)
    try:
        dwm = ctypes.WinDLL("dwmapi")
        pref = ctypes.c_int(2)  # DWMWCP_ROUND
        dwm.DwmSetWindowAttribute(wt.HWND(hwnd), 33, ctypes.byref(pref), 4)
    except OSError:
        pass
    return hwnd


def set_window_dark_mode(tk_window_id: int, dark: bool) -> None:
    """Enables/disables the dark title bar on Windows 10/11 for a Tk window."""
    hwnd = user32.GetParent(tk_window_id) or tk_window_id
    val = ctypes.c_int(1 if dark else 0)
    try:
        dwm = ctypes.WinDLL("dwmapi")
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Win11 / Win10 20H1+); 19 on older Win10
        if dwm.DwmSetWindowAttribute(wt.HWND(hwnd), 20, ctypes.byref(val), 4) != 0:
            dwm.DwmSetWindowAttribute(wt.HWND(hwnd), 19, ctypes.byref(val), 4)
    except OSError:
        pass


def system_uses_dark_theme() -> bool:
    """True if Windows AppsUseLightTheme is 0 (dark mode)."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as k:
            val, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return val == 0
    except OSError:
        return False


def set_app_dark_mode(theme: str) -> None:
    """Sets Win32 context-menu dark mode (used by the pystray tray menu) on Win10 1903+."""
    if sys.getwindowsversion().build < 18362:
        return
    # PreferredAppMode: 1 = AllowDark, 2 = ForceDark, 3 = ForceLight
    mode = 2 if theme == "dark" else (3 if theme == "light" else 1)
    try:
        ux = ctypes.WinDLL("uxtheme")
        set_pref = ux[135]
        set_pref.argtypes = [ctypes.c_int]
        set_pref.restype = ctypes.c_int
        set_pref(mode)
        flush = ux[136]
        flush.argtypes = []
        flush.restype = None
        flush()
    except (OSError, AttributeError, ValueError):
        pass


# --- keyboard ----------------------------------------------------------------
def send_ctrl_c() -> None:
    KEYUP = 0x0002
    user32.keybd_event(VK_CONTROL, 0x1D, 0, 0)
    user32.keybd_event(0x43, 0x2E, 0, 0)
    user32.keybd_event(0x43, 0x2E, KEYUP, 0)
    user32.keybd_event(VK_CONTROL, 0x1D, KEYUP, 0)


# --- clipboard ---------------------------------------------------------------
# Formats that are GDI handles rather than global memory: their bytes are not copied.
_GDI_FORMATS = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}


class Clipboard:
    """Clipboard operations. Use from a single thread (it owns a hidden window)."""

    def __init__(self) -> None:
        self._hwnd = None

    def _open(self) -> bool:
        if self._hwnd is None:
            self._hwnd = user32.CreateWindowExW(0, "STATIC", "pdf_en_clip", 0, 0, 0, 0, 0,
                                                None, None, None, None)
        for _ in range(25):
            if user32.OpenClipboard(self._hwnd):
                return True
            time.sleep(0.02)
        return False

    @staticmethod
    def sequence() -> int:
        return user32.GetClipboardSequenceNumber()

    def snapshot(self) -> list[tuple[int, bytes]] | None:
        if not self._open():
            return None
        items: list[tuple[int, bytes]] = []
        try:
            fmt = user32.EnumClipboardFormats(0)
            while fmt:
                if fmt not in _GDI_FORMATS:
                    h = user32.GetClipboardData(fmt)
                    if h:
                        size = kernel32.GlobalSize(h)
                        ptr = kernel32.GlobalLock(h)
                        if ptr and size:
                            items.append((fmt, ctypes.string_at(ptr, size)))
                        if ptr:
                            kernel32.GlobalUnlock(h)
                fmt = user32.EnumClipboardFormats(fmt)
        finally:
            user32.CloseClipboard()
        return items

    def restore(self, items: list[tuple[int, bytes]]) -> None:
        if not self._open():
            return
        try:
            user32.EmptyClipboard()
            for fmt, data in items:
                if not data:
                    continue
                h = kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
                if not h:
                    continue
                ptr = kernel32.GlobalLock(h)
                if not ptr:
                    kernel32.GlobalFree(h)
                    continue
                ctypes.memmove(ptr, data, len(data))
                kernel32.GlobalUnlock(h)
                if not user32.SetClipboardData(fmt, h):
                    kernel32.GlobalFree(h)
        finally:
            user32.CloseClipboard()

    def get_text(self) -> str | None:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT) or not self._open():
            return None
        try:
            h = user32.GetClipboardData(CF_UNICODETEXT)
            if not h:
                return None
            ptr = kernel32.GlobalLock(h)
            try:
                return ctypes.wstring_at(ptr) if ptr else None
            finally:
                kernel32.GlobalUnlock(h)
        finally:
            user32.CloseClipboard()

    def copy_selection(self, restore: bool = True, timeout: float = 0.6) -> str | None:
        """Sends Ctrl+C to the active window and returns the copied text.
        Returns None if nothing was copied (e.g. there is no selection)."""
        saved = self.snapshot() if restore else None
        seq = self.sequence()
        send_ctrl_c()
        deadline = time.monotonic() + timeout
        while self.sequence() == seq and time.monotonic() < deadline:
            time.sleep(0.01)
        if self.sequence() == seq:
            return None
        time.sleep(0.03)  # the program may still be adding more formats
        text = self.get_text()
        if restore and saved is not None:
            self.restore(saved)
        return text
