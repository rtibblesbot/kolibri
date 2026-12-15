"""Send scan codes through SendInput under each Windows layout."""

import ctypes
import os
import subprocess
import time
from ctypes import wintypes

import check

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x1
KEYEVENTF_KEYUP = 0x2
KEYEVENTF_SCANCODE = 0x8
MOUSEEVENTF_LEFTDOWN = 0x2
MOUSEEVENTF_LEFTUP = 0x4
KLF_ACTIVATE = 0x1
WM_INPUTLANGCHANGEREQUEST = 0x50


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = (("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT))


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.LoadKeyboardLayoutW.argtypes = [wintypes.LPCWSTR, wintypes.UINT]
user32.LoadKeyboardLayoutW.restype = ctypes.c_void_p
user32.GetForegroundWindow.restype = wintypes.HWND
user32.PostMessageW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    ctypes.c_void_p,
]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = ctypes.c_void_p

# Scan code set 1, as a US 105-key keyboard sends them.
KEYS = [
    ("Backquote", 0x29),
    *[(f"Digit{n}", 0x01 + n) for n in range(1, 10)],
    ("Digit0", 0x0B),
    ("Minus", 0x0C),
    ("Equal", 0x0D),
    *[(f"Key{c}", 0x10 + i) for i, c in enumerate("QWERTYUIOP")],
    ("BracketLeft", 0x1A),
    ("BracketRight", 0x1B),
    ("Backslash", 0x2B),
    *[(f"Key{c}", 0x1E + i) for i, c in enumerate("ASDFGHJKL")],
    ("Semicolon", 0x27),
    ("Quote", 0x28),
    ("IntlBackslash", 0x56),
    *[(f"Key{c}", 0x2C + i) for i, c in enumerate("ZXCVBNM")],
    ("Comma", 0x33),
    ("Period", 0x34),
    ("Slash", 0x35),
]
SHIFT = (0x2A, False)
ALTGR = (0x38, True)
SPACE = (0x39, False)
ESCAPE = (0x01, False)

LAYOUTS = [
    ("Persian (Standard)", "00050429"),
    ("Persian", "00000429"),
    ("Pashto (Afghanistan)", "00000463"),
    ("Urdu", "00000420"),
    ("Arabic (101)", "00000401"),
    ("Greek", "00000408"),
]


def send(*inputs):
    array = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT)) != len(inputs):
        raise ctypes.WinError(ctypes.get_last_error())
    time.sleep(0.01)


def scan(code, extended, up):
    flags = KEYEVENTF_SCANCODE
    if extended:
        flags |= KEYEVENTF_EXTENDEDKEY
    if up:
        flags |= KEYEVENTF_KEYUP
    return INPUT(
        type=INPUT_KEYBOARD, u=_INPUTUNION(ki=KEYBDINPUT(wScan=code, dwFlags=flags))
    )


def tap(key, modifiers=()):
    for modifier in modifiers:
        send(scan(*modifier, up=False))
    send(scan(*key, up=False))
    send(scan(*key, up=True))
    for modifier in reversed(modifiers):
        send(scan(*modifier, up=True))


class Browser:
    def __init__(self, name, exe, args):
        self.name = name
        self.exe = exe
        self.args = args

    def available(self):
        return os.path.exists(self.exe)

    def launch(self, url, profile):
        if self.name == "Firefox":
            check.write_firefox_prefs(profile)
        args = [arg.format(profile=profile) for arg in self.args]
        return subprocess.Popen([self.exe, *args, url])

    def close(self, process):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], check=False)
        process.wait(30)


class Driver:
    platform = "Windows"
    keys = KEYS
    states = (
        ("none", ()),
        ("Shift", (SHIFT,)),
        ("AltGr", (ALTGR,)),
        ("Shift+AltGr", (SHIFT, ALTGR)),
    )

    def layouts(self):
        return LAYOUTS

    def browsers(self):
        return [
            Browser(
                "Chrome",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                [
                    "--user-data-dir={profile}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--start-maximized",
                    "--disable-features=Translate",
                ],
            ),
            Browser(
                "Firefox",
                r"C:\Program Files\Mozilla Firefox\firefox.exe",
                ["-profile", "{profile}", "-no-remote", "-new-instance"],
            ),
        ]

    def code_name(self, key):
        return key[0]

    def press_all(self, keys, modifiers):
        for _, code in keys:
            tap((code, False), modifiers)
            tap(SPACE)
        tap(ESCAPE)

    def activate(self, browser):
        self.click_center()

    def click_center(self):
        user32.SetCursorPos(
            user32.GetSystemMetrics(0) // 2, user32.GetSystemMetrics(1) // 2
        )
        for flag in (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP):
            send(INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(dwFlags=flag))))

    def select_layout(self, klid):
        hkl = user32.LoadKeyboardLayoutW(klid, KLF_ACTIVATE)
        hwnd = user32.GetForegroundWindow()
        user32.PostMessageW(hwnd, WM_INPUTLANGCHANGEREQUEST, 0, hkl)
        time.sleep(1)
        active = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(hwnd, None))
        return f"{active or 0:x}"


if __name__ == "__main__":
    check.main(Driver)
