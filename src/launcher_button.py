"""仅在暖暖官方启动器显示“启动游戏”时操作一次。"""
import ctypes
import re
import time

import cv2
import numpy as np
import win32api
import win32con
import win32gui
import win32ui

from src.game_launch import game_running, launcher_window


def launcher_frame(hwnd):
    if (not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd)
            or not win32gui.IsWindowEnabled(hwnd)):
        return None
    _, _, width, height = win32gui.GetClientRect(hwnd)
    if not (760 <= width <= 4096 and height > 0 and abs(width / height - 16 / 9) < .04):
        return None
    dc = win32gui.GetDC(hwnd)
    source = target = bitmap = previous = None
    try:
        source = win32ui.CreateDCFromHandle(dc)
        target = source.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source, width, height)
        previous = target.SelectObject(bitmap)
        if not ctypes.windll.user32.PrintWindow(ctypes.c_void_p(hwnd), ctypes.c_void_p(target.GetSafeHdc()), 3):
            return None
        pixels = np.frombuffer(bitmap.GetBitmapBits(True), dtype=np.uint8).reshape(height, width, 4)
        return cv2.cvtColor(pixels, cv2.COLOR_BGRA2BGR)
    finally:
        if previous is not None:
            target.SelectObject(previous)
        if bitmap is not None:
            win32gui.DeleteObject(bitmap.GetHandle())
        if target is not None:
            target.DeleteDC()
        win32gui.ReleaseDC(hwnd, dc)


def button_label(frame, reader):
    if frame is None:
        return ''
    height, width = frame.shape[:2]
    # 仅检查主按钮的文字，不包括旁边的电源图标和其余广告。
    patch = frame[round(height*.854):round(height*.925), round(width*.768):round(width*.885)]
    gold = cv2.inRange(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV), (6, 55, 110), (38, 255, 255))
    if (gold > 0).mean() < .32:
        return ''
    image = cv2.resize(patch, (363, 124), interpolation=cv2.INTER_CUBIC)
    results = reader.ocr(image)
    rows = results[0] if results and results[0] else []
    if len(rows) != 1 or rows[0][1][1] < .88:
        return ''
    return re.sub(r'\s+', '', rows[0][1][0]).casefold()


def press_start(path, hwnd, shape):
    if (game_running() or launcher_window(path) != hwnd
            or not win32gui.IsWindowEnabled(hwnd) or win32gui.IsIconic(hwnd)
            or not win32gui.IsWindowVisible(hwnd)):
        return False
    _, _, width, height = win32gui.GetClientRect(hwnd)
    if (height, width) != tuple(shape[:2]):
        return False
    point = win32api.MAKELONG(round(width*.826), round(height*.89))
    win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, point)
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, point)
    try:
        time.sleep(.10)
    finally:
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, point)
    return True


def follow_launch(path, get_reader, cancel, notify):
    """两次确认同一窗口、同一按钮。不会点击下载、安装、更新或修复。"""
    fallback = '请在官方启动器中检查登录或更新提示。'
    deadline = time.monotonic() + 35
    previous = None
    while time.monotonic() < deadline and not cancel.wait(.75):
        if game_running():
            return '游戏正在运行，等待连接。'
        hwnd = launcher_window(path)
        frame = launcher_frame(hwnd) if hwnd else None
        if frame is None:
            previous = None
            continue
        label = button_label(frame, get_reader())
        if label in ('游戏运行中', '游戏启动中', 'running', 'gamerunning'):
            return '游戏正在启动，等待连接。'
        if label not in ('启动游戏', 'startgame', 'launchgame'):
            previous = None
            if label:
                return fallback
            continue
        current = (hwnd, frame.shape)
        if previous != current:
            previous = current
            continue
        if cancel.is_set() or not press_start(path, hwnd, frame.shape):
            return fallback
        notify('已点击启动游戏，正在等待游戏窗口。')
        for _ in range(100):
            if cancel.wait(1) or game_running():
                return '游戏正在启动，等待连接。'
        return '还没有看到游戏窗口，请检查官方启动器的提示。'
    return fallback
