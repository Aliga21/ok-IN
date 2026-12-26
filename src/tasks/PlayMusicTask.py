"""
PlayMusicTask.py - 自动弹奏乐谱一次性任务
========================================
在无限暖暖"演奏"界面自动弹奏乐谱，乐谱为 JSON 文件（兼容 Whimbox 乐谱宏格式）。

乐谱 JSON 格式（参考 Whimbox https://github.com/nikkigallery/Whimbox）：
{
    "info": {"type": "乐谱", "name": "曲名", "version": "3.0", ...},
    "steps": [
        {"type": "keyboard", "key": "a", "action": "press"},   # 按下音符键
        {"type": "keyboard", "key": "a", "action": "release"}, # 松开音符键
        {"type": "gap", "duration": 0.15},                     # 音符间隔（节拍）
        {"type": "loop", "loop_count": 2, "loop_steps": 3},    # 循环片段
        {"type": "mouse", "key": "mouse_left", "action": "press", "position": [960, 540]}
    ]
}

按键注入与 Whimbox 一致：win32api.keybd_event（虚拟键码注入），
每次操作前确保游戏窗口在前台（is_foreground 检查 + set_foreground 激活）。

作者：AutoNikki
"""

import ctypes
import json
import os
import string
import sys
import time

from ok import BaseTask, Logger
from qfluentwidgets import FluentIcon

import win32api
import win32con
import win32gui
import win32process

# 导入 MIDI 转乐谱核心模块（用于 GUI 内直接转换 .mid）
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.midi_sheet_converter import convert_midi_to_sheet

logger = Logger.get_logger(__name__)

# 乐谱存放目录（相对项目根目录）
SHEET_FOLDER = os.path.join("configs", "sheets")

# ==================== Windows API 定义 ====================
# 用户32动态库（键盘虚拟键码转换）
user32 = ctypes.WinDLL('user32', use_last_error=True)
# 单字符键转虚拟键码（与 Whimbox input.py 一致）
VkKeyScanA = ctypes.windll.user32.VkKeyScanA

# 窗口恢复常量（用于从最小化恢复）
SW_RESTORE = 9

# 虚拟键码表（参考 Whimbox vkcode.py，按键名 -> 虚拟键码）
VK_CODE = {
    'backspace': 0x08, 'tab': 0x09, 'clear': 0x0C, 'enter': 0x0D,
    'shift': 0x10, 'ctrl': 0x11, 'alt': 0x12, 'pause': 0x13,
    'caps_lock': 0x14, 'esc': 0x1B, 'space': 0x20,
    'page_up': 0x21, 'page_down': 0x22, 'end': 0x23, 'home': 0x24,
    'left_arrow': 0x25, 'up_arrow': 0x26, 'right_arrow': 0x27, 'down_arrow': 0x28,
    'print_screen': 0x2C, 'ins': 0x2D, 'del': 0x2E,
    '0': 0x30, '1': 0x31, '2': 0x32, '3': 0x33, '4': 0x34,
    '5': 0x35, '6': 0x36, '7': 0x37, '8': 0x38, '9': 0x39,
    'a': 0x41, 'b': 0x42, 'c': 0x43, 'd': 0x44, 'e': 0x45, 'f': 0x46,
    'g': 0x47, 'h': 0x48, 'i': 0x49, 'j': 0x4A, 'k': 0x4B, 'l': 0x4C,
    'm': 0x4D, 'n': 0x4E, 'o': 0x4F, 'p': 0x50, 'q': 0x51, 'r': 0x52,
    's': 0x53, 't': 0x54, 'u': 0x55, 'v': 0x56, 'w': 0x57, 'x': 0x58,
    'y': 0x59, 'z': 0x5A,
    'numpad_0': 0x60, 'numpad_1': 0x61, 'numpad_2': 0x62, 'numpad_3': 0x63,
    'numpad_4': 0x64, 'numpad_5': 0x65, 'numpad_6': 0x66, 'numpad_7': 0x67,
    'numpad_8': 0x68, 'numpad_9': 0x69,
    'f1': 0x70, 'f2': 0x71, 'f3': 0x72, 'f4': 0x73, 'f5': 0x74, 'f6': 0x75,
    'f7': 0x76, 'f8': 0x77, 'f9': 0x78, 'f10': 0x79, 'f11': 0x7A, 'f12': 0x7B,
    'num_lock': 0x90, 'scroll_lock': 0x91,
    'left_shift': 0xA0, 'right_shift': 0xA1,
    'left_control': 0xA2, 'right_control': 0xA3,
    'left_menu': 0xA4, 'right_menu': 0xA5,
    '+': 0xBB, ',': 0xBC, '-': 0xBD, '.': 0xBE, '/': 0xBF, ';': 0xBA,
    '[': 0xDB, '\\': 0xDC, ']': 0xDD, "'": 0xDE,
}


class PlayMusicTask(BaseTask):
    """自动弹奏乐谱一次性任务：加载乐谱 JSON 并在演奏界面按节拍注入按键。

    实现流程（参考 Whimbox RunMacroTask / InteractionNormal）：
    1. 加载并解析乐谱 JSON（兼容 Whimbox"乐谱"宏格式）
    2. 等待进入演奏界面（OCR 检测"演奏"标题）
    3. 确保游戏窗口在前台
    4. 按步骤依次执行：keyboard 按键、gap 延时、loop 循环
    5. 结束时松开所有按住的键，避免卡键
    """

    def __init__(self, *args, **kwargs):
        """初始化自动弹奏任务"""
        super().__init__(*args, **kwargs)

        # 任务基本信息
        self.name = "Play Music Sheet"
        self.description = '自动演奏你选择的乐谱。'
        self.icon = FluentIcon.MUSIC

        # 任务默认配置（默认选择第一个可用乐谱）
        default_sheet = self._first_sheet_name()
        self.default_config.update({
            "Music Sheet": default_sheet,
            "Performance Title": ["演奏"],
            "Exit Performance Text": ["退出演奏", "Exit Performance"],
            "Check Area Left": 0.7,
            "Check Area Top": 0.7,
            "Check Area Right": 1.0,
            "Check Area Bottom": 1.0,
            "Performance Check Interval": 1.0,
            "Time Scale": 1.0,
            "Start Delay": 1.0,
            "Wait Timeout": 20,
            "MIDI Base Note": 60,
        })

        # 配置项描述
        self.config_description.update({'Music Sheet': '选择要演奏的曲子。', 'Performance Title': '演奏页面显示的文字，一般不用改。', 'Exit Performance Text': '退出演奏按钮上的文字，一般不用改。', 'Check Area Left': '一般不用改。', 'Check Area Top': '一般不用改。', 'Check Area Right': '一般不用改。', 'Check Area Bottom': '一般不用改。', 'Performance Check Interval': '每隔多少秒确认仍在弹琴。', 'Time Scale': '调整演奏速度，1 为原速。', 'Start Delay': '点击开始后，等待多少秒再弹琴。', 'Wait Timeout': '最多等待多少秒进入弹琴页面。', 'MIDI Base Note': '导入曲谱时的最低音，默认 60，一般不用改。'})

        # 配置控件类型：乐谱下拉框 + 打开目录按钮 + MIDI 转换按钮
        self.config_type.update({
            "Music Sheet": {
                "type": "drop_down",
                "options": self._list_sheets(),  # 动态扫描乐谱目录
            },
            "Open Sheets Folder": {
                "type": "button",
                "text": "打开乐谱文件夹",
                "icon": FluentIcon.FOLDER,
                "callback": self._open_sheets_folder,
            },
            "Convert MIDI to Sheet": {
                "type": "button",
                "text": "导入曲谱",
                "icon": FluentIcon.MUSIC,
                "callback": self._convert_midi,
            },
        })

        # 状态标记：当前按住的键集合（防止卡键）
        # 普通用户只需选曲、调速度；保留旧设置供兼容使用。
        for key in ('Performance Title', 'Exit Performance Text', 'Check Area Left',
                    'Check Area Top', 'Check Area Right', 'Check Area Bottom',
                    'Performance Check Interval'):
            self.config_type[key] = {'hidden': True}
        self.pressing_keys = set()
        # 上次演奏界面检查时间（用于限频，避免每步都 OCR）
        self._last_perf_check = 0.0


    # ==================== 主流程 ====================

    def run(self):
        """一次性任务主流程：加载乐谱 -> 确认演奏界面 -> 依次弹奏"""
        # 获取配置
        sheet_name = self.config.get("Music Sheet", "")
        performance_title = self.config.get("Performance Title", ["演奏"])
        time_scale = float(self.config.get("Time Scale", 1.0))
        start_delay = float(self.config.get("Start Delay", 1.0))
        wait_timeout = float(self.config.get("Wait Timeout", 20))

        # 步骤1: 由下拉框选择的乐谱名解析完整路径
        sheet_file = self._resolve_sheet_path(sheet_name)
        if not sheet_file:
            self.log_info(self.tr("未选择乐谱，请先在任务配置的下拉框中选择乐谱。"), notify=True)
            return

        # 步骤2: 加载并解析乐谱 JSON
        steps = self._load_sheet(sheet_file)
        if steps is None:
            self.log_info(self.tr("乐谱文件加载失败：{file}").format(file=sheet_file), notify=True)
            return

        self.log_info(self.tr("乐谱加载成功：共{count}个步骤。").format(count=len(steps)))

        # 步骤3: 等待进入演奏界面（OCR 检测标题，超时则失败）
        self.log_info(self.tr("等待进入演奏界面..."))
        result = self.wait_ocr(match=performance_title, time_out=wait_timeout)
        if not result:
            self.log_info(self.tr("未检测到演奏界面，已超时。"), notify=True)
            return
        self.log_info(self.tr("已进入演奏界面。"))

        # 步骤4: 确保游戏窗口在前台（失败则放弃弹奏）
        if not self._ensure_foreground():
            self.log_info(self.tr("游戏窗口未在前台，放弃弹奏。"), notify=True)
            return

        # 步骤5: 等待开始延时（让用户有时间点击开始演奏/光标就位）
        if start_delay > 0:
            self.log_info(self.tr("等待 {seconds} 秒后开始...").format(seconds=start_delay))
            self.sleep(start_delay)

        # 步骤6: 依次执行乐谱步骤
        self.log_info(self.tr("开始弹奏..."))
        try:
            success = self._execute_steps(steps, time_scale=time_scale)
            if success:
                self.log_info(self.tr("乐谱弹奏完成。"), notify=True)
            else:
                self.log_info(self.tr("乐谱弹奏提前结束。"))
        finally:
            # 无论成功失败都松开所有按住的键，避免卡键
            self._release_all_keys()

    # ==================== 乐谱加载 ====================

    def _sheets_dir(self) -> str:
        """获取乐谱存放目录的绝对路径（确保存在）

        Returns:
            str: 乐谱目录绝对路径
        """
        dir_path = os.path.join(os.getcwd(), SHEET_FOLDER)
        os.makedirs(dir_path, exist_ok=True)
        return dir_path

    def _list_sheets(self) -> list:
        """扫描乐谱目录，返回所有可用乐谱 JSON 文件名

        Returns:
            list: 乐谱文件名列表（不含路径，如 ["song1.json", "song2.json"]）
        """
        dir_path = self._sheets_dir()
        try:
            sheets = [f for f in sorted(os.listdir(dir_path)) if f.endswith(".json")]
        except OSError:
            sheets = []
        return sheets

    def _first_sheet_name(self) -> str:
        """获取第一个可用乐谱文件名（作为下拉框默认值）

        Returns:
            str: 第一个乐谱文件名；无乐谱时返回空字符串
        """
        sheets = self._list_sheets()
        return sheets[0] if sheets else ""

    def _resolve_sheet_path(self, sheet_name: str):
        """将下拉框选择的乐谱文件名解析为完整路径

        兼容两种存储：仅文件名（来自下拉框，拼接乐谱目录）或完整路径。

        Args:
            sheet_name: 乐谱文件名或完整路径

        Returns:
            str | None: 存在的乐谱文件路径；不存在返回 None
        """
        if not sheet_name:
            return None
        # 若已是完整路径且存在，直接使用
        if os.path.exists(sheet_name):
            return sheet_name
        # 否则按文件名在乐谱目录中查找
        full_path = os.path.join(self._sheets_dir(), sheet_name)
        if os.path.exists(full_path):
            return full_path
        self.log_info(self.tr("未找到乐谱：{name}").format(name=sheet_name))
        return None

    def _convert_midi(self):
        """GUI 按钮回调：选择 .mid 文件并转换为乐谱 JSON（写入乐谱目录）

        转换成功后：更新下拉框选项列表，并把新乐谱设为当前选择，
        用户直接点击"运行"即可弹奏新转换的乐谱。
        """
        # 弹出文件选择器选 .mid
        try:
            from PySide6.QtWidgets import QFileDialog
            midi_path, _ = QFileDialog.getOpenFileName(
                None, self.tr("选择要导入的曲谱"), "",
                self.tr("曲谱文件 (*.mid *.midi);;所有文件 (*)"))
        except Exception as e:
            self.log_info(self.tr("打开文件选择窗口失败: {reason}").format(reason=e))
            return

        if not midi_path:
            self.log_info(self.tr("已取消选择曲谱文件。"))
            return

        # 获取转换参数（最低琴键音高）
        base_note = int(self.config.get("MIDI Base Note", 60))

        # 执行转换，输出到乐谱目录
        song_name = os.path.splitext(os.path.basename(midi_path))[0]
        out_path = os.path.join(self._sheets_dir(), f"{song_name}.json")
        self.log_info(self.tr("正在导入曲谱..."))
        result = convert_midi_to_sheet(midi_path, out_path, base_note=base_note,
                                       song_name=song_name)

        if not result["success"]:
            self.log_info(self.tr("转换失败：{reason}").format(reason=result['message']), notify=True)
            return

        # 转换成功：刷新下拉框选项，并把新乐谱设为当前选择
        sheet_name = os.path.basename(out_path)
        if "Music Sheet" in self.config_type:
            self.config_type["Music Sheet"]["options"] = self._list_sheets()
        try:
            self.config["Music Sheet"] = sheet_name
            self.config.save_file()
        except Exception as e:
            self.log_debug(f"保存设置失败: {e}")

        # 刷新配置界面中的下拉框，让新乐谱立即出现并选中
        self._refresh_sheet_dropdown(sheet_name)

        self.log_info(self.tr("乐谱转换成功，已在任务配置中选择：{name}").format(name=sheet_name), notify=True)

    def _open_sheets_folder(self):
        """GUI 按钮回调：打开乐谱存放目录（configs/sheets）

        方便用户把从网站下载的 MIDI / 乐谱 JSON 文件放入该目录。
        """
        try:
            folder = self._sheets_dir()
            os.startfile(folder)
            self.log_info(self.tr("已打开乐谱目录：{folder}").format(folder=folder))
        except Exception as e:
            self.log_info(self.tr("打开乐谱目录失败：{reason}").format(reason=e))

    def _refresh_sheet_dropdown(self, selected_name: str):
        """刷新配置界面中 Music Sheet 下拉框的选项并选中新乐谱

        由于下拉框的选项列表在配置界面构建时固定，MIDI 转换新增乐谱后
        需手动把新选项插入已渲染的 ComboBox 中。

        Args:
            selected_name: 要选中并插入的新乐谱文件名
        """
        try:
            from ok import og
            main_window = getattr(og, 'main_window', None)
            if main_window is None:
                return
            onetime_tab = getattr(main_window, 'onetime_tab', None)
            if onetime_tab is None:
                return
            # 在一次性任务卡片中找到本任务对应的卡片
            for card in getattr(onetime_tab, 'card_widgets', []):
                if getattr(card, 'task', None) is not self:
                    continue
                widget = card.config_widget_by_key.get("Music Sheet")
                if widget is None or not hasattr(widget, 'combo_box'):
                    continue
                combo = widget.combo_box
                # 新乐谱的翻译显示文本（与 LabelAndDropDown 构造时一致）
                tr_name = og.app.tr(selected_name)
                # 避免重复插入
                exists = any(combo.itemText(i) == tr_name for i in range(combo.count()))
                combo.blockSignals(True)
                if not exists:
                    combo.addItem(tr_name)
                combo.setCurrentText(tr_name)
                combo.blockSignals(False)
                # 维护翻译映射，保证选中后能反查出原始文件名
                if hasattr(widget, 'tr_dict'):
                    widget.tr_dict[tr_name] = selected_name
                return
        except Exception as e:
            self.log_debug(f"刷新乐谱列表失败: {e}")

    def _load_sheet(self, sheet_file: str):
        """加载并解析乐谱 JSON 文件（兼容 Whimbox"乐谱"宏格式）

        兼容两种结构：
        - 标准格式：{"info": {...}, "steps": [...]}
        - 直接数组：[...]

        Returns:
            list | None: 步骤列表；解析失败返回 None
        """
        try:
            with open(sheet_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            # 标准格式：含 info 字段的对象
            if isinstance(data, dict):
                if "steps" not in data:
                    self.log_info(self.tr("乐谱文件缺少 演奏内容：{file}").format(file=sheet_file))
                    return None
                steps = data["steps"]
                info = data.get("info", {})
                self.log_debug(f"乐谱信息：名称={info.get('name')}, 类型={info.get('type')}, 版本={info.get('version')}")
            elif isinstance(data, list):
                # 简化格式：直接是步骤数组
                steps = data
            else:
                self.log_info(self.tr("乐谱文件格式无效：{file}").format(file=sheet_file))
                return None

            if not isinstance(steps, list) or len(steps) == 0:
                self.log_info(self.tr("乐谱没有步骤。"))
                return None

            return steps

        except json.JSONDecodeError as e:
            self.log_info(self.tr("无法读取乐谱：{reason}").format(reason=e))
            return None
        except Exception as e:
            self.log_info(self.tr("加载乐谱出错：{reason}").format(reason=e))
            return None

    # ==================== 步骤执行（参考 Whimbox RunMacroTask） ====================

    def _execute_steps(self, steps: list, start: int = 0, end: int | None = None, depth: int = 0, time_scale: float = 1.0) -> bool:
        """递归执行步骤列表，支持 loop 循环嵌套（参考 Whimbox _execute_range）

        Args:
            steps: 步骤列表
            start: 起始下标
            end: 结束下标（不含）
            depth: 当前循环嵌套深度（仅用于日志）
            time_scale: 节拍倍率

        Returns:
            bool: True=正常完成；False=中途停止
        """
        end = len(steps) if end is None else end
        i = start
        while i < end:
            # 检查任务是否被用户停止（Stop 按钮会禁用任务，enabled 变 False）
            if not self.enabled:
                self.log_info(self.tr("任务被用户停止。"))
                return False

            step = steps[i]

            # 音符步骤前周期性确认仍在演奏界面（右下角存在"退出演奏"文字）
            if step.get("type") in ("keyboard", "mouse"):
                if not self._check_performance_periodic():
                    self.log_info(self.tr("未检测到'退出演奏'，已退出演奏界面，停止弹奏。"))
                    return False

            # 循环步骤：递归执行循环体
            if step.get("type") == "loop":
                body_end = i + 1 + int(step.get("loop_steps", 0))
                loop_count = int(step.get("loop_count", 0))
                self.log_debug(f"{'  ' * depth}循环 {loop_count} 次（步骤 {i + 1}~{body_end - 1})")
                for iteration in range(loop_count):
                    if not self.enabled:
                        self.log_info(self.tr("任务被用户停止。"))
                        return False
                    self.log_debug(f"{'  ' * depth}循环进度 {iteration + 1}/{loop_count}")
                    if not self._execute_steps(steps, i + 1, body_end, depth + 1, time_scale):
                        return False
                i = body_end
                continue

            # 普通步骤
            if not self._execute_step(step, time_scale):
                return False
            i += 1

        return True

    def _check_performance_periodic(self) -> bool:
        """周期性检查是否仍在乐器演奏界面（带间隔限频）

        在每个音符步骤前调用：距上次检查未超过间隔则直接返回 True（避免拖慢节奏）；
        超过间隔才真正 OCR 右下角区域，检测不到"退出演奏"文字说明已退出演奏界面。

        Returns:
            bool: True=仍在演奏界面（或未到检查时间）；False=已退出演奏界面
        """
        # 限频：未到检查间隔则默认仍在演奏界面
        now = time.time()
        interval = float(self.config.get("Performance Check Interval", 1.0))
        if now - self._last_perf_check < interval:
            return True
        self._last_perf_check = now

        # 获取检查区域与目标文字配置
        ocr_left = float(self.config.get("Check Area Left", 0.7))
        ocr_top = float(self.config.get("Check Area Top", 0.7))
        ocr_right = float(self.config.get("Check Area Right", 1.0))
        ocr_bottom = float(self.config.get("Check Area Bottom", 1.0))
        exit_text = self.config.get("Exit Performance Text", ["退出演奏", "Exit Performance"])

        # 构建右下角 OCR 搜索区域并识别"退出演奏"
        search_box = self.box_of_screen(ocr_left, ocr_top, ocr_right, ocr_bottom)
        try:
            texts = self.ocr(box=search_box, match=exit_text, log=False)
        except Exception as e:
            self.log_debug(f"确认演奏页面失败: {e}")
            return False

        if texts:
            self.log_debug(f"确认在演奏界面（检测到'{texts[0].name}'）。")
            return True
        return False

    def _execute_step(self, step: dict, time_scale: float = 1.0) -> bool:
        """执行单个步骤（参考 Whimbox _execute_step）

        Args:
            step: 步骤字典
            time_scale: 节拍倍率

        Returns:
            bool: True=执行成功；False=未知类型
        """
        step_type = step.get("type")

        if step_type == "gap":
            # 音符间隔（节拍），乘以倍率
            duration = float(step.get("duration", 0)) * time_scale
            if duration > 0:
                self.sleep(duration)
            return True

        elif step_type == "keyboard":
            # 键盘按键：按下/松开
            key = step.get("key")
            action = step.get("action")
            if not key:
                self.log_debug("键盘步骤缺少按键。")
                return True
            if action == "press":
                self._key_down(key)
            elif action == "release":
                self._key_up(key)
            return True

        elif step_type == "mouse":
            # 鼠标按键：先移动到位置再按下/松开
            key = step.get("key") or "mouse_left"
            action = step.get("action")
            position = step.get("position")
            if position and len(position) == 2:
                self._mouse_move(position[0], position[1])
            if action == "press":
                self._mouse_down(key)
            elif action == "release":
                self._mouse_up(key)
            return True

        else:
            # 未知步骤类型（如 wait_game_page 等，本任务不处理）
            self.log_debug(f"未知步骤类型：{step_type}")
            return True

    # ==================== 按键注入（Whimbox 方法） ====================

    def _get_vk(self, key: str) -> int | None:
        """将按键名转换为虚拟键码（与 Whimbox input.py / vkcode.py 一致）

        Args:
            key: 按键名（单字符如 'a'，或特殊键名如 'space'）

        Returns:
            int | None: 虚拟键码；无法识别返回 None
        """
        # 单字符可打印键：用 VkKeyScanA 转换
        if len(key) == 1 and key in string.printable:
            return VkKeyScanA(ord(key)) & 0xFF
        # 特殊键：查虚拟键码表
        return VK_CODE.get(key.lower())

    def _key_down(self, key: str):
        """按下按键（win32api.keybd_event 注入）

        Args:
            key: 按键名
        """
        vk = self._get_vk(key)
        if vk is None:
            self.log_debug(f"未知按键：{key}")
            return
        win32api.keybd_event(vk, 0, 0, 0)
        self.pressing_keys.add(key)
        self.log_debug(f"按下： {key} (vk={vk:#x})")

    def _key_up(self, key: str):
        """松开按键（win32api.keybd_event 注入）

        Args:
            key: 按键名
        """
        vk = self._get_vk(key)
        if vk is None:
            self.log_debug(f"未知按键：{key}")
            return
        win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)
        self.pressing_keys.discard(key)
        self.log_debug(f"松开： {key} (vk={vk:#x})")

    def _release_all_keys(self):
        """松开所有仍按住的键（任务结束清理，防止卡键）"""
        for key in list(self.pressing_keys):
            self._key_up(key)
        if self.pressing_keys:
            self.log_info(self.tr("已松开所有按住的键。"))
        self.pressing_keys.clear()

    def _mouse_move(self, x: int, y: int):
        """移动鼠标到窗口内坐标（通过 ClientToScreen 转屏幕坐标）

        Args:
            x: 窗口内 X 坐标
            y: 窗口内 Y 坐标
        """
        hwnd_window = self.hwnd
        if not hwnd_window or not hwnd_window.hwnd:
            return
        try:
            screen_x, screen_y = win32gui.ClientToScreen(hwnd_window.hwnd, (int(x), int(y)))
            win32api.SetCursorPos((screen_x, screen_y))
        except Exception as e:
            self.log_debug(f"移动鼠标失败: {e}")

    def _mouse_down(self, key: str):
        """按下鼠标按键

        Args:
            key: 鼠标按键名（mouse_left / mouse_right / mouse_middle）
        """
        button = {
            "mouse_left": win32con.MOUSEEVENTF_LEFTDOWN,
            "mouse_right": win32con.MOUSEEVENTF_RIGHTDOWN,
            "mouse_middle": win32con.MOUSEEVENTF_MIDDLEDOWN,
        }.get(key)
        if button:
            win32api.mouse_event(button, 0, 0, 0, 0)

    def _mouse_up(self, key: str):
        """松开鼠标按键

        Args:
            key: 鼠标按键名
        """
        button = {
            "mouse_left": win32con.MOUSEEVENTF_LEFTUP,
            "mouse_right": win32con.MOUSEEVENTF_RIGHTUP,
            "mouse_middle": win32con.MOUSEEVENTF_MIDDLEUP,
        }.get(key)
        if button:
            win32api.mouse_event(button, 0, 0, 0, 0)

    # ==================== 窗口前台检查与激活（Whimbox 方法） ====================

    def _ensure_foreground(self) -> bool:
        """确保游戏窗口在前台（Whimbox set_foreground 逻辑）

        每次开始弹奏前调用：若窗口已在前台直接返回 True；
        否则用 AttachThreadInput + SetForegroundWindow 强制激活。

        Returns:
            bool: True=游戏窗口已在/已成功置为前台；False=无法前置
        """
        hwnd_window = self.hwnd
        if not hwnd_window or not hwnd_window.hwnd:
            self.log_info(self.tr("无窗口句柄。"))
            return False

        hwnd = hwnd_window.hwnd
        self.log_info(self.tr("确认游戏窗口：{hwnd}...").format(hwnd=hwnd))

        # 情况1: 窗口已在前台
        if hwnd_window.is_foreground():
            self.log_info(self.tr("窗口已在前台。"))
            return True

        # 情况2: 强制激活（AttachThreadInput + SetForegroundWindow）
        self.log_info(self.tr("窗口不在前台，强制激活中..."))
        try:
            # 恢复最小化
            if win32gui.IsIconic(hwnd):
                self.log_info(self.tr("正在恢复游戏窗口……"))
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                self.sleep(0.3)

            # 获取线程ID
            current_tid = win32api.GetCurrentThreadId()
            target_tid, _ = win32process.GetWindowThreadProcessId(hwnd)
            fg_hwnd = win32gui.GetForegroundWindow()
            fg_tid = 0
            if fg_hwnd:
                fg_tid, _ = win32process.GetWindowThreadProcessId(fg_hwnd)
            self.log_info(self.tr("窗口信息：当前={current}, 目标={target}, 前台={foreground}").format(
                current=current_tid, target=target_tid, foreground=fg_tid))

            def _safe_attach(src: int, dst: int, attach: bool, label: str) -> bool:
                """安全地附加/分离线程输入队列"""
                if not src or not dst or src == dst:
                    return False
                try:
                    win32process.AttachThreadInput(src, dst, attach)
                    return True
                except Exception as e:
                    self.log_info(self.tr("连接游戏窗口失败: {reason}").format(reason=e))
                    return False

            # 附加线程后调用 SetForegroundWindow，绕过系统焦点限制
            attached_fg = _safe_attach(current_tid, fg_tid, True, 'foreground')
            attached_target = _safe_attach(current_tid, target_tid, True, 'target')
            try:
                win32gui.SetForegroundWindow(hwnd)
                self.log_info(self.tr("已尝试显示游戏窗口"))
            finally:
                if attached_target:
                    _safe_attach(current_tid, target_tid, False, 'target-detach')
                if attached_fg:
                    _safe_attach(current_tid, fg_tid, False, 'foreground-detach')

            # 等待激活生效并验证
            self.sleep(0.5)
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

    # ==================== 配置验证 ====================

    def validate_config(self, key, value):
        """验证配置项的合法性"""
        if key == "Time Scale":
            val = float(value)
            if not (0.1 <= val <= 5.0):
                return "Time Scale must be between 0.1 and 5.0. 速度倍率必须在0.1到5.0之间。"
        if key == "Wait Timeout":
            val = float(value)
            if not (1 <= val <= 120):
                return "Wait Timeout must be between 1 and 120 seconds. 等待超时必须为1到120秒。"
        if key == "MIDI Base Note":
            val = int(value)
            if not (36 <= val <= 84):
                return "MIDI Base Note must be between 36 and 84. 基准音必须在36到84之间（MIDI音符号）。"
        if key == "Music Sheet":
            # 校验所选乐谱存在
            if self._resolve_sheet_path(value) is None and self._list_sheets():
                return "Selected sheet not found. 所选乐谱不存在，请重新选择。"
        if key == "Performance Check Interval":
            val = float(value)
            if not (0.1 <= val <= 30.0):
                return "Performance Check Interval must be between 0.1 and 30.0 seconds. 演奏检测间隔必须在0.1到30.0秒之间。"
        if key in ("Check Area Left", "Check Area Top", "Check Area Right", "Check Area Bottom"):
            val = float(value)
            if not (0.0 <= val <= 1.0):
                return "Check Area value must be between 0.0 and 1.0. 检测区域数值必须在0.0到1.0之间。"
        # 使用 default_config 而非 self.config（因为 validate_config 在 Config 构造期间被调用，self.config 尚未赋值）
        if key == "Check Area Left":
            right = float(self.default_config.get("Check Area Right", 1.0))
            if float(value) >= right:
                return "Left must be less than Right. 左侧值必须小于右侧值。"
        if key == "Check Area Right":
            left = float(self.default_config.get("Check Area Left", 0.7))
            if float(value) <= left:
                return "Right must be greater than Left. 右侧值必须大于左侧值。"
        if key == "Check Area Top":
            bottom = float(self.default_config.get("Check Area Bottom", 1.0))
            if float(value) >= bottom:
                return "Top must be less than Bottom. 顶部值必须小于底部值。"
        if key == "Check Area Bottom":
            top = float(self.default_config.get("Check Area Top", 0.7))
            if float(value) <= top:
                return "Bottom must be greater than Top. 底部值必须大于顶部值。"
        return None
