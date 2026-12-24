"""无限暖暖菜单快捷键；不修改弹琴音符或页面内的操作键。"""
OPTION = '无限暖暖快捷键'
KEY_NAMES = {'l': '奇想日历', 'm': '地图', 'j': '奇迹之旅', 'h': '商城', 'p': '相机'}
DEFAULTS = {name: key for key, name in KEY_NAMES.items()}


def resolve_menu_key(key, settings):
    name = KEY_NAMES.get(key.lower()) if isinstance(key, str) else None
    if name is None:
        return key
    value = settings.get(name, key)
    return value.strip().lower() if isinstance(value, str) and value.strip() else key
