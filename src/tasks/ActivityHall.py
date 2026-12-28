"""版本活动共用的大厅入口，只从已确认的游戏主画面或大厅进入。"""
import re

from src.tasks.GameKeys import world_menu_available

TITLE = (0, 0, .29, .115)
HALL = re.compile('活动大厅')
REWARD = re.compile('恭喜[获狀]得|获得奖励')
CONTINUE = re.compile('空白(?:区域|处).*继续|点击.*继续')


def in_hall(task):
    return bool(task.ocr(*TITLE, match=HALL))


def reward_visible(task):
    return bool(task.ocr(.32, .14, .68, .39, match=REWARD))


def close_reward(task):
    """只关可继续的奖励页。下方即使已隐约出现主画面，也要等遮罩消失。"""
    if not reward_visible(task):
        return False
    if not task.wait_ocr(.74, .885, 1, 1, match=CONTINUE, time_out=4):
        return False
    if not task.hwnd.is_foreground() or not reward_visible(task):
        return False
    task.send_key('f', down_time=.11, after_sleep=.72)
    return bool(task.wait_until(lambda: not reward_visible(task), time_out=5, settle_time=.33))


def open_event(task, section, entry, ready):
    if not in_hall(task):
        if not task.wait_until(lambda: world_menu_available(task), time_out=3):
            return False
        task.send_key('k', down_time=.12, after_sleep=1.2)
        if not task.wait_ocr(*TITLE, match=HALL, time_out=7):
            return False
    if ready():
        return True
    tab = task.ocr(.25, 0, .75, .11, match=re.compile(section))
    if len(tab) != 1:
        return False
    task.click_box(tab[0], after_sleep=1.25)
    if ready():
        return True
    for attempt in range(5):
        if not in_hall(task):
            return False
        items = task.ocr(.025, .10, .155, .94, match=entry)
        if len(items) == 1:
            task.click_box(items[0], after_sleep=1.1)
            return bool(task.wait_until(ready, time_out=5))
        if attempt < 4:
            task.scroll_relative(.09, .60, 12 if attempt == 0 else -4)
            task.sleep(.68)
    return False


def leave_hall(task):
    if not in_hall(task):
        return False
    task.send_key('esc', down_time=.1, after_sleep=1)
    return bool(task.wait_until(lambda: world_menu_available(task), time_out=6))
