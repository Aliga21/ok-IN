"""
LoginTask.py - 自动登录触发器任务
==================================
通过OCR识别"点击进入游戏"文字后，模拟鼠标点击进入游戏。

点击实现参考 Whimbox 项目（https://github.com/nikkigallery/Whimbox）：
- 窗口检测：通过窗口句柄判断是否在前台（is_foreground）
- 窗口激活：AttachThreadInput + SetForegroundWindow（set_foreground）
- 点击方式：win32api.SetCursorPos 移动鼠标 + win32api.mouse_event 左键点击
- 每次点击前都检查窗口是否前台，非前台强制激活，失败则放弃本次点击

作者：AutoNikki
"""

import ctypes
import re
import time

from ok import Logger
from src.tasks.AutomaticTask import AutomaticTask

# win32 API（Whimbox 点击实现依赖的库，已验证 pywin32 已安装）
import win32api
import win32con
import win32gui
import win32process

logger = Logger.get_logger(__name__)

# ==================== Windows API 定义 ====================
# 用户32动态库（坐标转换、鼠标位置等底层 API）
user32 = ctypes.WinDLL('user32', use_last_error=True)
# 内核32动态库（获取错误码）
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

# 窗口恢复常量（用于从最小化恢复）
SW_RESTORE = 9

# 点结构（屏幕/客户区坐标，供 ClientToScreen 使用）
class POINT(ctypes.Structure):
    """点结构（x, y 坐标）"""
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

# 矩形结构（窗口/客户区边界，供坐标转换备用方案使用）
class RECT(ctypes.Structure):
    """矩形结构（left, top, right, bottom）"""
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]

# 登录文字匹配模式（支持中英文）
LOGIN_TEXTS = [
    "点击进入游戏",
    "Tap to Enter Game",
    re.compile(r'点击.*进入', re.IGNORECASE),
    re.compile(r'Tap.*Enter', re.IGNORECASE),
]

# 协议同意文字
AGREE_TEXTS = [
    "同意",
    "Agree",
    re.compile(r'同意|Agree', re.IGNORECASE),
]

# 点击验证等待时间（秒）：点击前重新 OCR 确认按钮仍存在，避免游戏自身流程干扰
LOGIN_CLICK_SETTLE_TIME = 2


class LoginTask(AutomaticTask):
    """自动登录触发器任务：通过OCR识别登录提示文字后点击对应位置进入游戏。

    实现流程（参考 Whimbox）：
    1. OCR检测登录文字位置
    2. 等待验证后二次确认
    3. 确保游戏窗口在前台（is_foreground 检查 + set_foreground 激活）
    4. 使用 win32api 模拟鼠标点击（SetCursorPos + mouse_event）
    5. 处理协议同意弹窗
    """

    def __init__(self, *args, **kwargs):
        """初始化登录任务"""
        print("[LoginTask] __init__ called")
        try:
            super().__init__(*args, **kwargs)
        except Exception as e:
            print(f"[LoginTask] super().__init__ error: {e}")
            import traceback
            traceback.print_exc()
            raise

        # 任务基本信息
        self.name = "Auto Login"
        self.description = '自动进入游戏。'
        self.trigger_interval = 3

        # 支持的语言列表（空列表表示支持所有语言）
        self.supported_languages = []

        # 任务默认配置
        self.default_config.update({
            "_enabled": True,
            "Login Text": ["点击进入游戏", "Tap to Enter Game"],
            "OCR Area Top": 0.40,
            "OCR Area Bottom": 0.85,
            "OCR Area Left": 0.25,
            "OCR Area Right": 0.75,
            "Verify Time": LOGIN_CLICK_SETTLE_TIME,
            "Click Offset X": 0,
            "Click Offset Y": 0,
        })

        # 配置项描述
        self.config_description.update({
            "Login Text": "Login screen text to detect. 登录界面待检测文字。",
            "OCR Area Top": "Top Y coordinate of OCR search area (0.0~1.0). OCR搜索区域顶部Y坐标。",
            "OCR Area Bottom": "Bottom Y coordinate of OCR search area (0.0~1.0). OCR搜索区域底部Y坐标。",
            "OCR Area Left": "Left X coordinate of OCR search area (0.0~1.0). OCR搜索区域左侧X坐标。",
            "OCR Area Right": "Right X coordinate of OCR search area (0.0~1.0). OCR搜索区域右侧X坐标。",
            "Verify Time": "Wait time before re-verifying login button (seconds). 点击前重新验证登录按钮的等待时间（秒）。",
            "Click Offset X": "Click X offset in pixels (for fine-tuning). 点击X偏移量（像素，用于微调）。",
            "Click Offset Y": "Click Y offset in pixels (for fine-tuning). 点击Y偏移量（像素，用于微调）。",
        })

        # 状态标记：是否已进入游戏（防止重复点击）
        self._logged_in = False
        from src.tasks.TaskPresentation import apply_task_presentation
        apply_task_presentation(self)

    @property
    def logged_in(self):
        """是否已进入游戏的只读属性"""
        return self._logged_in

    @logged_in.setter
    def logged_in(self, value):
        """设置已进入游戏状态"""
        self._logged_in = value

    # ==================== 核心检测与点击流程 ====================

    def run(self, accept_agreement=True):  # 允许一条龙任务仅使用已登录角色的进服入口。
        """触发器核心方法：OCR检测登录文字并点击（Whimbox 方法）"""
        if self.logged_in:
            return False

        # 获取配置
        login_text = self.config.get("Login Text", ["点击进入游戏"])
        ocr_top = self.config.get("OCR Area Top", 0.40)
        ocr_bottom = self.config.get("OCR Area Bottom", 0.85)
        ocr_left = self.config.get("OCR Area Left", 0.25)
        ocr_right = self.config.get("OCR Area Right", 0.75)
        verify_time = self.config.get("Verify Time", LOGIN_CLICK_SETTLE_TIME)
        offset_x = self.config.get("Click Offset X", 0)
        offset_y = self.config.get("Click Offset Y", 0)

        # 构建OCR搜索区域（相对坐标 0.0~1.0 转绝对像素框）
        search_box = self.box_of_screen(ocr_left, ocr_top, ocr_right, ocr_bottom)

        try:
            # 第一轮OCR检测
            texts = self.ocr(box=search_box, log=self.debug)
            if texts:
                self.log_debug(
                    f"OCR found: {[(t.name, t.x, t.y) for t in texts]}"
                )
            else:
                self.log_debug("No text found in search area")
                return False

            # 查找登录文字
            matched_boxes = self.find_boxes(texts, match=login_text, boundary=search_box)

            if matched_boxes:
                login_match = matched_boxes[0]
                self.log_info(self.tr(
                    "Detected '{name}' at ({x}, {y}), verifying... 检测到登录按钮，验证中..."
                ).format(name=login_match.name, x=login_match.x, y=login_match.y))

                # 等待后二次验证（避免游戏自身动画/流程干扰）
                self.sleep(verify_time)
                texts = self.ocr(box=search_box, log=False)
                matched_boxes = self.find_boxes(texts, match=login_text, boundary=search_box)

                if not matched_boxes:
                    self.log_debug("按钮消失。")
                    return False

                login_match = matched_boxes[0]

                # 确保游戏窗口在前台（Whimbox：点击前必须前台，失败则放弃本次点击）
                if not self._ensure_foreground():
                    self.log_info(self.tr("游戏窗口未在前台，跳过本次点击。"))
                    return False

                # 计算点击坐标（相对文字框中心，可加偏移微调）
                relative_x = 0.5 + (offset_x / max(1, login_match.width))
                relative_y = 0.5 + (offset_y / max(1, login_match.height))
                relative_x = max(0, min(1, relative_x))
                relative_y = max(0, min(1, relative_y))

                # 转换坐标：客户区坐标 → 屏幕坐标
                screen_x, screen_y = self._game_to_screen_coordinates(
                    login_match, relative_x, relative_y
                )

                if screen_x is None:
                    self.log_info(self.tr("无法获取坐标。"))
                    return False

                self.log_info(self.tr(
                    "Clicking at screen ({x}, {y})... 点击中..."
                ).format(x=screen_x, y=screen_y))

                # 执行点击（Whimbox：SetCursorPos + mouse_event）
                self._whimbox_click(screen_x, screen_y)
                self.sleep(1.0)

                self.log_info(self.tr("点击已执行。"))
                return True

            # 检测协议同意弹窗
            if accept_agreement and texts:  # 仅在调用者启用协议处理时匹配同意按钮。
                agree_boxes = self.find_boxes(texts, match=AGREE_TEXTS, boundary=search_box)
                if agree_boxes:
                    agree_match = agree_boxes[0]
                    self.log_info(self.tr(
                        "Detected agreement dialog, clicking... 检测到协议弹窗，点击中..."
                    ))
                    # 确保窗口前台后点击
                    if not self._ensure_foreground():
                        self.log_info(self.tr("游戏窗口未在前台，跳过本次点击。"))
                        return False
                    screen_x, screen_y = self._game_to_screen_coordinates(agree_match, 0.5, 0.5)
                    if screen_x is not None:
                        self._whimbox_click(screen_x, screen_y)
                        self.sleep(1.0)
                        self.log_info(self.tr("协议已同意。"))
                        return True

        except Exception as e:
            self.log_info(self.tr("检测错误：{reason}").format(reason=e))
            import traceback
            self.log_debug(traceback.format_exc())

        return False

    # ==================== 窗口前台检查与激活（Whimbox 方法） ====================

    def _ensure_foreground(self) -> bool:
        """确保游戏窗口在前台（Whimbox set_foreground 逻辑）

        每次点击前都必须调用：若窗口已在前台直接返回 True；
        否则用 AttachThreadInput + SetForegroundWindow 强制激活，
        激活后验证前台，失败返回 False（调用方应放弃本次点击）。

        Returns:
            bool: True=游戏窗口已在/已成功置为前台；False=无法前置
        """
        hwnd_window = self.hwnd
        if not hwnd_window or not hwnd_window.hwnd:
            self.log_info(self.tr("无窗口句柄。"))
            return False

        hwnd = hwnd_window.hwnd
        self.log_debug(f"Check foreground hwnd={hwnd}...")

        # 情况1: 窗口已在前台，无需激活
        if hwnd_window.is_foreground():
            self.log_info(self.tr("窗口已在前台。"))
            return True

        # 情况2: 窗口不在前台，强制激活（Whimbox set_foreground 实现）
        self.log_info(self.tr("窗口不在前台，强制激活中..."))

        try:
            # 恢复最小化
            if win32gui.IsIconic(hwnd):
                self.log_info(self.tr("正在恢复游戏窗口……"))
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                self.sleep(0.3)

            # 获取线程ID（当前线程 / 目标窗口线程 / 前台窗口线程）
            current_tid = win32api.GetCurrentThreadId()
            target_tid, _ = win32process.GetWindowThreadProcessId(hwnd)
            fg_hwnd = win32gui.GetForegroundWindow()
            fg_tid = 0
            if fg_hwnd:
                fg_tid, _ = win32process.GetWindowThreadProcessId(fg_hwnd)

            self.log_debug(f"Threads: current={current_tid}, target={target_tid}, fg={fg_tid}")

            def _safe_attach(src: int, dst: int, attach: bool, label: str) -> bool:
                """安全地附加/分离线程输入队列（避免无效句柄报错）"""
                if not src or not dst or src == dst:
                    return False
                try:
                    win32process.AttachThreadInput(src, dst, attach)
                    return True
                except Exception as e:
                    self.log_debug(f"AttachThreadInput {label} failed: {e}")
                    return False

            # 附加线程后调用 SetForegroundWindow，绕过系统焦点限制
            attached_fg = _safe_attach(current_tid, fg_tid, True, 'foreground')
            attached_target = _safe_attach(current_tid, target_tid, True, 'target')
            try:
                win32gui.SetForegroundWindow(hwnd)
                self.log_info(self.tr("已尝试显示游戏窗口"))
            finally:
                # 无论是否成功都必须分离线程
                if attached_target:
                    _safe_attach(current_tid, target_tid, False, 'target-detach')
                if attached_fg:
                    _safe_attach(current_tid, fg_tid, False, 'foreground-detach')

            # 等待窗口激活生效
            self.sleep(0.5)

            # 验证是否成功置顶
            current_fg = win32gui.GetForegroundWindow()
            if current_fg == hwnd or hwnd_window.is_foreground():
                self.log_info(self.tr("窗口已在前台。"))
                return True
            else:
                self.log_info(self.tr("无法将游戏窗口前置。"))
                return False

        except Exception as e:
            self.log_info(self.tr("窗口激活异常：{reason}").format(reason=e))
            return False

    # ==================== 点击实现（Whimbox 方法） ====================

    def _whimbox_click(self, screen_x: int, screen_y: int, move_delay: float = 0.3, click_delay: float = 0.1):
        """Whimbox 风格前台点击：SetCursorPos 移动 + mouse_event 左键点击

        与 Whimbox interaction_normal 实现一致：
        1. win32api.SetCursorPos 移动鼠标到目标屏幕坐标
        2. 等待（Whimbox 为 0.3s，让鼠标稳定、游戏响应光标）
        3. win32api.mouse_event(LEFTDOWN) 左键按下
        4. 保持按下 0.1s（模拟真实点击）
        5. win32api.mouse_event(LEFTUP) 左键抬起

        Args:
            screen_x: 屏幕X坐标（由 ClientToScreen 返回）
            screen_y: 屏幕Y坐标（由 ClientToScreen 返回）
            move_delay: 移动鼠标后到按下前的等待时间（秒）
            click_delay: 按下到抬起的持续时间（秒）
        """
        self.log_debug(f"Whimbox click ({screen_x}, {screen_y})")

        # 步骤1: 移动鼠标到目标位置（SetCursorPos 物理移动光标）
        win32api.SetCursorPos((screen_x, screen_y))
        self.log_debug(f"SetCursorPos OK: cursor set to ({screen_x}, {screen_y})")

        # 步骤2: 验证鼠标当前位置是否与目标一致
        cur_x, cur_y = win32api.GetCursorPos()
        self.log_debug(f"Cursor position: ({cur_x}, {cur_y}), target=({screen_x}, {screen_y})")

        # 步骤3: 等待鼠标稳定（Whimbox move 后 delay）
        self.sleep(move_delay)

        # 步骤4: 发送左键按下事件（mouse_event 注入到系统输入队列）
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        self.log_info(self.tr("已按下鼠标"))

        # 步骤5: 保持按下状态（模拟人类点击时长）
        self.sleep(click_delay)

        # 步骤6: 发送左键抬起事件
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        self.log_info(self.tr("已松开鼠标"))

        self.log_debug(f"Whimbox click DONE at ({screen_x}, {screen_y})")

    # ==================== 坐标转换 ====================

    def _game_to_screen_coordinates(self, box, relative_x=0.5, relative_y=0.5):
        """将游戏客户区坐标转换为屏幕坐标（Whimbox client_to_screen）

        使用 ClientToScreen Win32 API 转换，正确处理全屏和窗口模式：
        - 全屏模式：客户区坐标 ≈ 屏幕坐标
        - 窗口模式：客户区坐标 + 窗口边框/标题栏偏移 = 屏幕坐标

        Args:
            box: OCR 检测到的文字框（客户区坐标，ok-script 截图不缩放时即原始像素）
            relative_x: 文字框内点击的水平相对位置（0~1），默认中心 0.5
            relative_y: 文字框内点击的垂直相对位置（0~1），默认中心 0.5

        Returns:
            tuple: (screen_x, screen_y) 屏幕坐标；失败返回 (None, None)
        """
        try:
            hwnd_window = self.hwnd
            if not hwnd_window or not hwnd_window.hwnd:
                self.log_info(self.tr("暂时没有找到游戏窗口。"))
                return None, None

            hwnd = hwnd_window.hwnd

            # 计算游戏客户区内点击坐标（文字框中心或相对位置）
            game_x = int(box.x + box.width * relative_x)
            game_y = int(box.y + box.height * relative_y)

            # 使用 win32gui.ClientToScreen 转换客户区坐标 → 屏幕坐标
            screen_x, screen_y = win32gui.ClientToScreen(hwnd, (game_x, game_y))
            self.log_info(
                f"ClientToScreen OK: Game ({game_x}, {game_y}) -> "
                f"Screen ({screen_x}, {screen_y})"
            )

            # 获取窗口信息用于调试
            rect = win32gui.GetWindowRect(hwnd)
            self.log_debug(
                f"Window rect: left={rect[0]}, top={rect[1]}, "
                f"right={rect[2]}, bottom={rect[3]}"
            )

            return screen_x, screen_y

        except Exception as e:
            self.log_debug(f"Coordinate conversion error: {e}")
            import traceback
            self.log_debug(traceback.format_exc())
            return None, None

    # ==================== 配置验证 ====================

    def validate_config(self, key, value):
        """验证配置项的合法性"""
        config = self.config if self.config is not None else self.default_config

        if key in ("OCR Area Top", "OCR Area Bottom", "OCR Area Left", "OCR Area Right"):
            val = float(value)
            if not (0.0 <= val <= 1.0):
                return "Value must be between 0.0 and 1.0. 数值必须在0.0到1.0之间。"

        if key == "OCR Area Top":
            bottom = float(config.get("OCR Area Bottom", 0.75))
            if float(value) >= bottom:
                return "Top must be less than Bottom. 顶部值必须小于底部值。"
        if key == "OCR Area Bottom":
            top = float(config.get("OCR Area Top", 0.40))
            if float(value) <= top:
                return "Bottom must be greater than Top. 底部值必须大于顶部值。"
        if key == "OCR Area Left":
            right = float(config.get("OCR Area Right", 0.75))
            if float(value) >= right:
                return "Left must be less than Right. 左侧值必须小于右侧值。"
        if key == "OCR Area Right":
            left = float(config.get("OCR Area Left", 0.25))
            if float(value) <= left:
                return "Right must be greater than Left. 右侧值必须大于左侧值。"

        if key == "Verify Time":
            val = float(value)
            if not (0.0 <= val <= 30.0):
                return "Verify Time must be between 0.0 and 30.0 seconds. 验证时间必须在0.0到30.0秒之间。"

        if key in ("Click Offset X", "Click Offset Y"):
            val = int(value)
            if not (-100 <= val <= 100):
                return "Offset must be between -100 and 100 pixels. 偏移量必须在-100到100像素之间。"

        return None
