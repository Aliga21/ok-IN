"""
main.py - ok-IN 无限暖暖助手
======================================
启动前自动检测管理员权限：
- 无限暖暖游戏进程以管理员权限运行，Windows UIPI 会阻止普通权限进程
  向游戏窗口注入鼠标输入（SetCursorPos error=5 / SendInput error=87）。
- 参考 Whimbox 项目 main.py：非管理员权限时自动 UAC 提权重启。
"""

import os
import sys
import ctypes


def is_admin() -> bool:
    """检查当前进程是否以管理员权限运行"""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    """以管理员权限重新启动当前程序（自动 UAC 提权）

    使用 ShellExecuteW 的 runas 动词弹出 UAC 确认框，
    提权启动成功后退出当前普通权限进程。
    """
    script = os.path.abspath(__file__)
    # ShellExecuteW(父窗口, "runas", 解释器路径, 参数, 工作目录, 显示方式SW_SHOWNORMAL=1)
    result = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, f'-s "{script}"', None, 1)
    # 返回值 > 32 表示成功启动提权进程
    if result <= 32:
        print(f"管理员提权失败，错误码: {result}")
    # 无论是否提权成功都退出当前普通权限进程（避免双重启动）
    sys.exit(0)


if __name__ == '__main__':
    # 切换到脚本所在目录（确保 configs/、icons/ 等相对路径资源可访问）
    os.chdir(os.path.dirname(os.path.abspath(__file__)))

    # 检查管理员权限：非管理员时自动提权重启（游戏以管理员运行，必须同权限才能注入点击）
    if not is_admin():
        print("检测到非管理员权限，正在请求管理员权限重启（请在弹出的 UAC 窗口点击“是”）...")
        relaunch_as_admin()

    import ok
    from src.app_icons import APP_ID, current_icon
    from src.config import config

    # 独立任务栏分组，避免继承 Python 解释器的默认图标。
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    config['gui_icon'] = str(current_icon(config['config_folder']))
    ok = ok.OK(config)
    ok.start()
