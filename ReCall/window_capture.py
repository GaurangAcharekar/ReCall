"""Windows window picker support and native screen capture. No pip dependencies."""
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import struct
import sys
import zlib


def enable_dpi_awareness():
    if sys.platform == 'win32':
        try: C.windll.user32.SetProcessDpiAwarenessContext(C.c_void_p(-4))
        except (AttributeError, OSError):
            try: C.windll.user32.SetProcessDPIAware()
            except (AttributeError, OSError): pass

class WindowsCapture:
    def __init__(self):
        if sys.platform != 'win32': raise OSError('Window screenshots are available on Windows.')
        self.user = C.WinDLL('user32', use_last_error=True)
        self.gdi = C.WinDLL('gdi32', use_last_error=True)
        self.callback_type = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        specs = {
            'EnumWindows': ([self.callback_type, W.LPARAM], W.BOOL),
            'OpenInputDesktop': ([W.DWORD, W.BOOL, W.DWORD], W.HANDLE),
            'CloseDesktop': ([W.HANDLE], W.BOOL),
            'IsWindowVisible': ([W.HWND], W.BOOL), 'IsWindow': ([W.HWND], W.BOOL),
            'IsIconic': ([W.HWND], W.BOOL),
            'GetWindowTextLengthW': ([W.HWND], C.c_int),
            'GetWindowTextW': ([W.HWND, W.LPWSTR, C.c_int], C.c_int),
            'GetWindowThreadProcessId': ([W.HWND, C.POINTER(W.DWORD)], W.DWORD),
            'GetWindowRect': ([W.HWND, C.POINTER(W.RECT)], W.BOOL),
            'GetForegroundWindow': ([], W.HWND),
            'SetForegroundWindow': ([W.HWND], W.BOOL),
            'ShowWindow': ([W.HWND, C.c_int], W.BOOL),
            'GetSystemMetrics': ([C.c_int], C.c_int),
            'GetDC': ([W.HWND], W.HDC), 'ReleaseDC': ([W.HWND, W.HDC], C.c_int),
        }
        for name, (args, result) in specs.items():
            fn = getattr(self.user, name); fn.argtypes = args; fn.restype = result
        for name, args, result in [
            ('CreateCompatibleDC', [W.HDC], W.HDC),
            ('CreateCompatibleBitmap', [W.HDC, C.c_int, C.c_int], W.HBITMAP),
            ('SelectObject', [W.HDC, W.HANDLE], W.HANDLE),
            ('BitBlt', [W.HDC, C.c_int, C.c_int, C.c_int, C.c_int, W.HDC, C.c_int, C.c_int, W.DWORD], W.BOOL),
            ('GetDIBits', [W.HDC, W.HBITMAP, W.UINT, W.UINT, C.c_void_p, C.c_void_p, W.UINT], C.c_int),
            ('DeleteObject', [W.HANDLE], W.BOOL), ('DeleteDC', [W.HDC], W.BOOL),
        ]:
            fn = getattr(self.gdi, name); fn.argtypes = args; fn.restype = result
    def windows(self):
        result = []
        @self.callback_type
        def visit(hwnd, _):
            pid = W.DWORD()
            self.user.GetWindowThreadProcessId(hwnd, C.byref(pid))
            if pid.value == os.getpid() or not self.user.IsWindowVisible(hwnd): return True
            n = self.user.GetWindowTextLengthW(hwnd)
            if n:
                title = C.create_unicode_buffer(n+1)
                self.user.GetWindowTextW(hwnd, title, n+1)
                result.append((hwnd, title.value))
            return True
        if not self.user.EnumWindows(visit, 0): raise OSError('Could not list open windows.')
        return sorted(result, key=lambda item: item[1].casefold())
    def activate(self, hwnd):
        if not self.user.IsWindow(hwnd): raise OSError('That window has closed. Refresh the list.')
        if self.user.IsIconic(hwnd): self.user.ShowWindow(hwnd, 9)  # SW_RESTORE
        self.user.SetForegroundWindow(hwnd)
    def bounds(self, hwnd):
        if not self.user.IsWindow(hwnd) or self.user.IsIconic(hwnd): raise OSError('The selected window is unavailable or minimized.')
        if self.user.GetForegroundWindow() != hwnd:
            raise OSError('Windows could not bring the selected window forward. Open it, return to ReCall, and try again.')
        r = W.RECT()
        if not self.user.GetWindowRect(hwnd, C.byref(r)): raise OSError('Could not read the selected window size.')
        # DWM bounds exclude invisible resize borders on current Windows versions.
        try:
            dwm = C.WinDLL('dwmapi')
            fn = dwm.DwmGetWindowAttribute
            fn.argtypes = [W.HWND, W.DWORD, C.c_void_p, W.DWORD]; fn.restype = C.c_long
            frame = W.RECT()
            if fn(hwnd, 9, C.byref(frame), C.sizeof(frame)) == 0: r = frame
        except OSError: pass
        u = self.user
        vx, vy, vw, vh = [u.GetSystemMetrics(i) for i in (76, 77, 78, 79)]
        left, top = max(r.left, vx), max(r.top, vy)
        right, bottom = min(r.right, vx+vw), min(r.bottom, vy+vh)
        if right <= left or bottom <= top: raise OSError('The selected window is outside the visible screen.')
        return left, top, right-left, bottom-top
    def foreground(self):
        # A locked/secure desktop may be inaccessible to this ordinary user process.
        desktop = self.user.OpenInputDesktop(0, False, 0x0100)
        if not desktop: return None
        self.user.CloseDesktop(desktop)
        hwnd = self.user.GetForegroundWindow()
        if not hwnd: return None
        pid = W.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, C.byref(pid))
        n = self.user.GetWindowTextLengthW(hwnd)
        title = C.create_unicode_buffer(n+1)
        self.user.GetWindowTextW(hwnd, title, n+1)
        return {'handle':hwnd, 'pid':pid.value, 'title':title.value or 'Untitled window'}
    def capture_desktop(self, path):
        u = self.user
        return self.capture_rectangle(tuple(u.GetSystemMetrics(i) for i in (76,77,78,79)),path)
    def capture(self, hwnd, path):
        return self.capture_rectangle(self.bounds(hwnd), path)
    def capture_rectangle(self, rectangle, path):
        x, y, width, height = rectangle
        if width <= 0 or height <= 0 or width*height > 50000000:
            raise OSError('Screen dimensions are unsupported.')
        screen = self.user.GetDC(None)
        dc = bitmap = old = None
        try:
            if not screen: raise OSError('Could not access the screen.')
            dc = self.gdi.CreateCompatibleDC(screen)
            bitmap = self.gdi.CreateCompatibleBitmap(screen, width, height)
            if not dc or not bitmap: raise OSError('Could not allocate screenshot memory.')
            old = self.gdi.SelectObject(dc, bitmap)
            if not old or old == C.c_void_p(-1).value: raise OSError('Could not prepare the screenshot.')
            if not self.gdi.BitBlt(dc, 0, 0, width, height, screen, x, y, 0x00CC0020 | 0x40000000):
                raise OSError('Windows could not capture the screen.')
            self.gdi.SelectObject(dc, old); old = None
            # BITMAPINFOHEADER with a negative height requests top-down BGRA rows.
            info = C.create_string_buffer(struct.pack('<IiiHHIIiiII', 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0) + b'\0'*4)
            pixels = C.create_string_buffer(width*height*4)
            if self.gdi.GetDIBits(screen, bitmap, 0, height, pixels, info, 0) != height:
                raise OSError('Could not read screenshot pixels.')
            write_png(path, width, height, pixels.raw)
        finally:
            if old and dc: self.gdi.SelectObject(dc, old)
            if bitmap: self.gdi.DeleteObject(bitmap)
            if dc: self.gdi.DeleteDC(dc)
            if screen: self.user.ReleaseDC(None, screen)
        return path

def write_png(path, width, height, bgra):
    """Encode top-down BGRA screen bytes as a standard RGB PNG."""
    if width <= 0 or height <= 0 or len(bgra) != width*height*4:
        raise ValueError('Invalid screenshot dimensions or pixel buffer.')
    rows = bytearray()
    stride = width*4
    for y in range(height):
        row = bgra[y*stride:(y+1)*stride]
        rgb = bytearray(width*3)
        rgb[0::3] = row[2::4]; rgb[1::3] = row[1::4]; rgb[2::3] = row[0::4]
        rows.extend(b'\0'); rows.extend(rgb)
    def chunk(kind, payload):
        return struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', zlib.crc32(kind+payload) & 0xffffffff)
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')
    Path(path).write_bytes(png)
