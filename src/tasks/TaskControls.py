"""登录、剧情、钓鱼和弹琴共用的设置检查与前台操作。"""
from contextlib import contextmanager
import math
from threading import Event, Thread

import win32api
import win32con
import win32gui
import win32process


@contextmanager
def guard_inputs(watch, release):
    """等待游戏画面或暂停时也能及时松开按键。"""
    done = Event()
    watcher = Thread(target=watch, args=(done,), daemon=True)
    watcher.start()
    try:
        yield
    finally:
        done.set()
        watcher.join()
        release()


def area_box(task, prefix="OCR Area"):
    keys = [f"{prefix} {side}" for side in ("Left", "Top", "Right", "Bottom")]
    try:
        left, top, right, bottom = (float(task.config.get(k, task.default_config[k])) for k in keys)
    except (TypeError, ValueError, OverflowError):
        pass
    else:
        if 0 <= left < right <= 1 and 0 <= top < bottom <= 1:
            return task.box_of_screen(left, top, right, bottom)
    return task.box_of_screen(*(task.default_config[k] for k in keys))


def check_setting(task, key, value, limits):
    """配置加载期间还没有 config，单独编辑时要与同一区域的现值比较。"""
    prefix, _, side = key.rpartition(" ")
    area = prefix.endswith("Area") and side in ("Left", "Right", "Top", "Bottom")
    if not area and key not in limits:
        return
    low, high = (0, 1) if area else limits[key]
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return "请填写有效数字。"
    if not math.isfinite(number) or not low <= number <= high:
        return f"请填写不小于 {low} 的数值。" if math.isinf(high) else f"请填写 {low} 到 {high} 之间的数值。"
    if not area:
        if (key.startswith("Click Offset") or key.endswith(" Ms") or key == "MIDI Base Note") and not number.is_integer():
            return "请填写整数。"
        return
    if task.config is not None:
        first, last = ("Left", "Right") if side in ("Left", "Right") else ("Top", "Bottom")
        other = f"{prefix} {last if side == first else first}"
        try:
            edge = float(task.config.get(other, task.default_config[other]))
        except (TypeError, ValueError, OverflowError):
            edge = task.default_config[other]
        if not (number < edge if side == first else edge < number):
            return "左边必须在右边之前，上边必须在下边之前。"


def focused(window):
    return bool(window and window.hwnd and win32gui.GetForegroundWindow() == window.hwnd
                and not win32gui.IsIconic(window.hwnd))


def focus_game(task):
    """仅在开始操作前尝试切回游戏，结束后解除所有已成功的关联。"""
    window = task.hwnd
    if not window or not window.hwnd:
        return False
    hwnd = window.hwnd
    try:
        if focused(window):
            return True
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            task.sleep(.3)
        current = win32api.GetCurrentThreadId()
        attached = []
        try:
            for handle in (win32gui.GetForegroundWindow(), hwnd):
                if not handle:
                    continue
                target, _ = win32process.GetWindowThreadProcessId(handle)
                if target and target != current and target not in attached:
                    try:
                        win32process.AttachThreadInput(current, target, True)
                        attached.append(target)
                    except win32api.error:
                        pass
            win32gui.SetForegroundWindow(hwnd)
        finally:
            for target in reversed(attached):
                try:
                    win32process.AttachThreadInput(current, target, False)
                except win32api.error as exc:
                    task.log_debug(str(exc))
        task.sleep(.5)
        return window.hwnd == hwnd and focused(window)
    except (OSError, win32api.error) as exc:
        task.log_debug(str(exc))
        return False
