import numpy as np
from ok import ConfigOption
from src.game_launch import game_executable

version = "0.1.6"
#不需要修改version, Github Action打包会自动修改

from src.tasks.GameKeys import OPTION, DEFAULTS

key_config_option = ConfigOption(OPTION, DEFAULTS,
    description='填写你在无限暖暖中使用的菜单按键；没有改过游戏按键就保持默认。')


def make_bottom_right_black(frame): #可选. 某些游戏截图时遮挡UID使用
    """
    Changes a portion of the frame's pixels at the bottom right to black.

    Args:
        frame: The input frame (NumPy array) from OpenCV.

    Returns:
        The modified frame with the bottom-right corner blackened.  Returns the original frame
        if there's an error (e.g., invalid frame).
    """
    try:
        height, width = frame.shape[:2]  # Get height and width

        # Calculate the size of the black rectangle
        black_width = int(0.13 * width)
        black_height = int(0.025 * height)

        # Calculate the starting coordinates of the rectangle
        start_x = width - black_width
        start_y = height - black_height

        # Create a black rectangle (NumPy array of zeros)
        black_rect = np.zeros((black_height, black_width, frame.shape[2]), dtype=frame.dtype)  # Ensure same dtype

        # Replace the bottom-right portion of the frame with the black rectangle
        frame[start_y:height, start_x:width] = black_rect

        return frame
    except Exception as e:
        print(f"Error processing frame: {e}")
        return frame

config = {
    'custom_tasks': False,
    'custom_tabs': [["src.ui.AtelierTab", "AtelierTab"], ["src.ui.ToolsTab", "ToolsTab"]],
    'debug': False,  # Optional, default: False
    'use_gui': True, # 目前只支持True
    'config_folder': 'configs', #最好不要修改
    'global_configs': [key_config_option],
    'screenshot_processor': make_bottom_right_black, # 在截图的时候对frame进行修改, 可选
    'gui_icon': 'icons/icon.ico',
    'wait_until_before_delay': 0,
    'wait_until_check_delay': 0,
    'wait_until_settle_time': 0, #调用 wait_until时候, 在第一次满足条件的时候, 会等待再次检测, 以避免某些滑动动画没到预定位置就在动画路径中被检测到
    'ocr': { #可选, 使用的OCR库
        'lib': 'onnxocr',
        'auto_simplify': True, #自动繁体转简体, 需要ppocrv5等可以识别繁体的库
        'params': {
            'use_openvino': True,
        }
    },
    'windows': {  # Windows游戏请填写此设置
        'calculate_pc_exe_path': game_executable,
        'exe': ['X6Game-Win64-Shipping.exe'],  # 无限暖暖游戏进程名
        'hwnd_class': 'UnrealWindow',  # Unreal Engine游戏窗口类名，增加重名检查准确度
        'interaction': 'PyDirect',  # 使用PyDirect前台交互方式（与LoginTask中的SendInput前台点击配合）
        'capture_method': ['WGC', 'BitBlt_RenderFull', 'BitBlt'],  # Windows版本支持的话, 优先使用WGC, 否则使用BitBlt_Full. 支持的capture有 BitBlt, WGC, BitBlt_RenderFull, DXGI
        'check_hdr': False,  #当用户开启AutoHDR时候提示用户, 但不禁止使用
        'force_no_hdr': False,  #True=当用户开启AutoHDR时候禁止使用
        'require_bg': False  # 允许前台截图（配合前台点击使用）
    },
    'start_timeout': 120,  # default 60
    'window_size': { #ok-script窗口大小
        'width': 1060,
        'height': 720,
        'min_width': 720,
        'min_height': 450,
    },
    'supported_resolution': {
        'ratio': '16:9', #支持的游戏分辨率
        'min_size': (1280, 720), #支持的最低游戏分辨率
        'resize_to': [(2560, 1440), (1920, 1080), (1600, 900), (1280, 720)], #可选, 如果非16:9自动缩放为 resize_to
    },
    'links': {'default': {'github': 'https://github.com/Aliga21/ok-IN'}},
    'about': 'ok-IN 是玩家制作的无限暖暖助手，与游戏官方无关。'
             '<br><a href="https://github.com/Aliga21/ok-IN/releases/latest">查看发布记录</a>'
             '　<a href="https://github.com/Aliga21/ok-IN/issues">反馈问题</a>',
    'screenshots_folder': "screenshots", #截图存放目录, 每次重新启动会清空目录
    'gui_title': 'ok-IN · 无限暖暖助手',
    'version': version, #版本
    'my_app': ['src.globals', 'Globals'], #可选. 全局单例对象, 可以存放加载的模型, 使用og.my_app调用
    'onetime_tasks': [  # 用户点击触发的任务
        ["src.tasks.DailyWishesTask", "DailyWishesTask"],
        ["src.tasks.PlayMusicTask", "PlayMusicTask"],  # 自动弹琴：选择乐谱JSON后在演奏界面自动弹奏
        ["src.tasks.FlashTask", "FlashTask"],
        ["src.tasks.MiraCrownTask", "MiraCrownTask"],  # 独立检查奇迹之冠全部分类并补星。
        ["src.tasks.AlchemyTask", "AlchemyTask"],
        ["src.tasks.DivinationTask", "DivinationTask"],
        ["src.tasks.ArtistsTask", "ArtistsTask"],
        ["src.tasks.TravelTask", "TravelTask"],
        ["src.tasks.MasqueradeTask", "MasqueradeTask"],
        ["src.tasks.FrogTask", "FrogTask"],
    ],
    'trigger_tasks': [  # 后台自动触发的任务
        ["src.tasks.LoginTask", "LoginTask"],  # 自动登录：OCR识别"点击进入游戏"后点击屏幕中心
        ["src.tasks.SkipTask", "SkipTask"],  # 常驻识别剧情跳过和空白区域继续提示。
        ["src.tasks.FishingTask", "FishingTask"],  # 每次抛竿后自动接手。
    ],
}
