"""
midi_sheet_converter.py - MIDI 转无限暖暖乐谱 JSON 核心转换模块
================================================================
将 .mid 文件转换为 Whimbox 格式"乐谱"JSON，供 PlayMusicTask 弹奏。

转换原理：
1. 用 mido 解析 MIDI，提取音符的 note_on / note_off 事件，换算为绝对秒。
2. 把 MIDI 音符号映射到无限暖暖演奏界面的 21 个白键（3 个八度）：
   - 八度1 1-7 -> A S D F G H J
   - 八度2 h1-h7 -> Q W E R T Y U
   - 八度3（实际游戏中还有这7个）-> Z X C V B N M
   - 白键 pitch_class = 0 2 4 5 7 9 11；黑键默认向上取整到白键
3. 按绝对时间排序 press/release 事件，相邻时间差生成 gap 步骤。

作者：AutoNikki
"""

import json
import os
import time

try:
    import mido
except ImportError:
    mido = None

# ==================== 无限暖暖琴键映射（常量） ====================

# 无限暖暖演奏界面 21 个白键对应的键盘按键（低->高，共 3 个八度）
# 参考 infinity_nikki_auto_player 的已验证映射，并补充实际游戏中的第三八度：
#   八度1 1-7 -> A S D F G H J
#   八度2 h1-h7 -> Q W E R T Y U
#   八度3（实际游戏还有这7个）-> Z X C V B N M
PIANO_KEYS = ['a', 's', 'd', 'f', 'g', 'h', 'j',
              'q', 'w', 'e', 'r', 't', 'y', 'u',
              'z', 'x', 'c', 'v', 'b', 'n', 'm']

# MIDI pitch_class -> 白键序号（C=0, D=1, E=2, F=3, G=4, A=5, B=6）
WHITE_PITCH_MAP = {0: 0, 2: 1, 4: 2, 5: 3, 7: 4, 9: 5, 11: 6}
# 黑键 pitch_class -> 上方最近白键 pitch_class（半音向上取整）
BLACK_TO_WHITE_MAP = {1: 2, 3: 4, 6: 7, 8: 9, 10: 11}


def midi_note_to_white_index(note: int) -> int:
    """将 MIDI 音符号转换为绝对白键序号

    绝对白键序号 = 八度 * 7 + 该八度内白键序号。

    Args:
        note: MIDI 音符号（0-127）

    Returns:
        int: 绝对白键序号
    """
    octave = note // 12
    pitch_class = note % 12
    return octave * 7 + WHITE_PITCH_MAP[pitch_class]


def resolve_key(note: int, base_white_index: int, skip_black: bool):
    """将 MIDI 音符号解析为无限暖暖琴键按键名

    Args:
        note: MIDI 音符号
        base_white_index: 最低琴键对应的绝对白键序号
        skip_black: True=忽略黑键；False=黑键向上取整到白键

    Returns:
        str | None: 按键名；无法映射（黑键且忽略/超出范围）时返回 None
    """
    pitch_class = note % 12
    if pitch_class in BLACK_TO_WHITE_MAP:
        if skip_black:
            return None
        # 黑键向上取整到最近白键
        note = note - pitch_class + BLACK_TO_WHITE_MAP[pitch_class]

    key_pos = midi_note_to_white_index(note) - base_white_index
    # 超出 14 键范围的音符丢弃
    if key_pos < 0 or key_pos >= len(PIANO_KEYS):
        return None
    return PIANO_KEYS[key_pos]


def _parse_midi(midi_path: str):
    """解析 MIDI 文件，返回音符列表（含绝对秒）

    Args:
        midi_path: MIDI 文件路径

    Returns:
        list: [(note, start_sec, duration_sec), ...]
    """
    mid = mido.MidiFile(midi_path)
    ticks_per_beat = mid.ticks_per_beat

    # 收集所有轨道事件，转为绝对 tick
    events = []
    for track in mid.tracks:
        abs_tick = 0
        for msg in track:
            abs_tick += msg.time
            if msg.type in ('note_on', 'note_off'):
                events.append((abs_tick, msg.type, msg.note, getattr(msg, 'velocity', 0)))
            elif msg.type == 'set_tempo':
                events.append((abs_tick, 'set_tempo', msg.tempo, 0))
    events.sort(key=lambda e: e[0])

    # tick 转秒：分段记录 tempo 变化
    tempo_map = [(0, 500000)]  # 默认 120 BPM
    for abs_tick, msg_type, val, _ in events:
        if msg_type == 'set_tempo':
            tempo_map.append((abs_tick, val))

    def tick_to_sec(abs_tick: int) -> float:
        """把绝对 tick 转换为绝对秒（考虑 tempo 变化）

        Args:
            abs_tick: 绝对 tick

        Returns:
            float: 绝对秒
        """
        total_sec = 0.0
        prev_tick = 0
        prev_tempo = tempo_map[0][1]
        for t_tick, t_tempo in tempo_map[1:]:
            if t_tick > abs_tick:
                break
            total_sec += (t_tick - prev_tick) * prev_tempo / ticks_per_beat / 1e6
            prev_tick = t_tick
            prev_tempo = t_tempo
        total_sec += (abs_tick - prev_tick) * prev_tempo / ticks_per_beat / 1e6
        return total_sec

    # 配对音符 on/off
    note_starts = {}
    notes = []
    for abs_tick, msg_type, note, velocity in events:
        if msg_type == 'note_on' and velocity > 0:
            note_starts[note] = abs_tick
        else:
            if note in note_starts:
                notes.append((note, note_starts[note], abs_tick))
                del note_starts[note]
    # 未结束的音符用文件末尾截断
    last_tick = events[-1][0] if events else 0
    for note, start_tick in note_starts.items():
        notes.append((note, start_tick, max(start_tick + 1, last_tick)))
    notes.sort(key=lambda n: n[1])

    # 转成秒
    return [(note, tick_to_sec(start), tick_to_sec(end) - tick_to_sec(start))
            for note, start, end in notes]


def _build_steps(note_list: list, base_white_index: int, skip_black: bool):
    """将音符列表转换为 Whimbox 乐谱步骤序列

    Args:
        note_list: [(note, start_sec, duration_sec), ...]
        base_white_index: 最低琴键的绝对白键序号
        skip_black: True=忽略黑键

    Returns:
        (steps, dropped_count): 步骤列表；被丢弃的音符数
    """
    # 生成 press/release 事件，按绝对时间排序
    events = []
    dropped = 0
    for note, start, duration in note_list:
        key = resolve_key(note, base_white_index, skip_black)
        if key is None:
            dropped += 1
            continue
        events.append((start, True, key))               # press
        events.append((start + duration, False, key))   # release
    events.sort(key=lambda e: e[0])

    # 时间差 -> gap 步骤
    steps = []
    current_time = 0.0
    for t, is_press, key in events:
        gap = t - current_time
        if gap > 0.001:
            steps.append({"type": "gap", "duration": round(gap, 3)})
        if is_press:
            steps.append({"type": "keyboard", "key": key, "action": "press"})
        else:
            steps.append({"type": "keyboard", "key": key, "action": "release"})
        current_time = t
    return steps, dropped


def convert_midi_to_sheet(midi_path: str, out_path: str, base_note: int = 60,
                          skip_black: bool = False, song_name: str = None):
    """将 MIDI 文件转换为 Whimbox 格式乐谱 JSON（核心入口）

    Args:
        midi_path: MIDI 文件路径
        out_path: 输出 JSON 路径
        base_note: 最低琴键对应的 MIDI 音符号（默认60=中央C）
        skip_black: True=忽略黑键；False=黑键向上取整
        song_name: 歌曲名（默认取 MIDI 文件名）

    Returns:
        dict: {"success": bool, "steps": int, "dropped": int, "out_path": str, "message": str}
    """
    if mido is None:
        return {"success": False, "message": "未安装 mido 库，请运行：pip install mido"}

    # 解析 MIDI
    try:
        note_list = _parse_midi(midi_path)
    except Exception as e:
        return {"success": False, "message": f"MIDI 解析失败：{e}"}

    if not note_list:
        return {"success": False, "message": "MIDI 中没有有效音符"}

    # 计算基准白键序号并生成步骤
    base_white_index = midi_note_to_white_index(base_note)
    steps, dropped = _build_steps(note_list, base_white_index, skip_black)
    if not steps:
        return {"success": False, "message": f"所有音符都超出琴键范围或被忽略，请调整基准音（当前 {base_note}）"}

    # 写出 JSON
    if song_name is None:
        song_name = os.path.splitext(os.path.basename(midi_path))[0]
    sheet = {
        "info": {
            "type": "乐谱",
            "name": song_name,
            "version": "3.0",
            "update_time": time.strftime("%Y-%m-%d"),
        },
        "steps": steps,
    }
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(sheet, f, ensure_ascii=False, indent=4)
    except Exception as e:
        return {"success": False, "message": f"写文件失败：{e}"}

    msg = f"转换完成：{os.path.basename(out_path)}（{len(steps)} 步"
    if dropped:
        msg += f"，丢弃 {dropped} 个音符"
    msg += "）"
    return {"success": True, "steps": len(steps), "dropped": dropped,
            "out_path": out_path, "message": msg}
