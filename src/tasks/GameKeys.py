"""无限暖暖菜单快捷键；不修改弹琴音符或页面内的操作键。"""
import re

OPTION = '无限暖暖快捷键'
KEY_NAMES = {'l': '奇想日历', 'm': '地图', 'j': '奇迹之旅', 'h': '商城', 'p': '相机', 'k': '活动大厅'}
DEFAULTS = {name: key for key, name in KEY_NAMES.items()}
WORLD = re.compile(r"奇想日历|Whim Calendar", re.I)


def world_menu_available(task):
    if task.ocr(.60, .06, .88, .13, match=WORLD):
        return True
    # 深色背景下有时几个快捷入口会连成一行。
    text = ''.join(b.name for b in task.ocr(.55, .01, .998, .135, threshold=.5))
    if WORLD.search(text) or ('活动大厅' in text and ('无限之心' in text or '奇迹之旅' in text)):
        return True
    # 逆光、雪地可能会淹没整行白字。必须同时看到主界面两侧的快捷栏。
    hotkeys = ''.join(b.name.upper() for b in task.ocr(.60, .874, .982, .999, threshold=.6))
    if not all(word in hotkeys for word in ('CTRL', 'TAB', 'SHIFT')):
        return False
    top = ''.join(b.name.upper() for b in task.ocr(.006, .003, .255, .158, threshold=.6))
    return 'ESC' in top and 'F12' in top


def resolve_menu_key(key, settings):
    name = KEY_NAMES.get(key.lower()) if isinstance(key, str) else None
    if name is None:
        return key
    value = settings.get(name, key)
    return value.strip().lower() if isinstance(value, str) and value.strip() else key
