"""将本机 MIDI 文件转成 Whimbox 格式的 21 键乐谱。"""
from collections import Counter, defaultdict, deque
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time

try:
    import mido
except ImportError:
    mido = None


PIANO_KEYS = 'asdfghjqwertyuzxcvbnm'
# 黑键与其上方的白键共用一个按键。基准音也按相同方式处理。
WHITE_INDEX = (0, 1, 1, 2, 2, 3, 4, 4, 5, 5, 6, 6)


def midi_note_to_white_index(note):
    return note // 12 * 7 + WHITE_INDEX[note % 12]


def resolve_key(note, base_white_index, skip_black):
    if skip_black and note % 12 in (1, 3, 6, 8, 10):
        return None
    index = midi_note_to_white_index(note) - base_white_index
    if 0 <= index < len(PIANO_KEYS):
        return PIANO_KEYS[index]


def _parse_midi(midi_path):
    """按时间顺序累计变速段，保留同音重叠和文件尾尚未松开的音。"""
    mid = mido.MidiFile(midi_path)
    if mid.ticks_per_beat <= 0:
        raise ValueError("暂不支持这种计时方式。")
    events = []
    for track in mid.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type in ('note_on', 'note_off', 'set_tempo', 'end_of_track'):
                events.append((tick, msg))
    events.sort(key=lambda event: event[0])

    # 只在输出时转成秒，避免多次取整造成累计误差。
    units = mid.ticks_per_beat * 1_000_000
    previous = elapsed = 0
    tempo = 500000
    active = defaultdict(deque)
    notes = []
    for tick, msg in events:
        elapsed += (tick - previous) * tempo
        previous = tick
        if msg.type == 'set_tempo':
            tempo = msg.tempo
        elif msg.type != 'end_of_track':
            starts = active[msg.channel, msg.note]
            if msg.type == 'note_on' and msg.velocity:
                starts.append(elapsed)
            elif starts:
                start = starts.popleft()
                notes.append((msg.note, start / units, (elapsed - start) / units))
    for (_, note), starts in active.items():
        for start in starts:
            notes.append((note, start / units, (elapsed - start or tempo) / units))
    return sorted(notes, key=lambda note: note[1])


def _build_steps(note_list, base_white_index, skip_black):
    def millis(seconds):
        # 消除浮点误差，保证前一个音的结束与下一个音的开始落在同一毫秒。
        return round(round(seconds * 1000, 6))

    events = []
    dropped = 0
    for note, start, duration in note_list:
        key = resolve_key(note, base_white_index, skip_black)
        if key is None:
            dropped += 1
            continue
        events.append((millis(start), True, key))
        events.append((millis(start + duration), False, key))
    events.sort(key=lambda event: event[0])

    steps = []
    held = Counter()
    previous = 0
    for ms, press, key in events:
        held[key] += 1 if press else -1
        if not press and held[key]:
            continue  # 同键仍有其他声部在弹，最后一个声部结束时才松开。
        if ms > previous:
            steps.append({"type": "gap", "duration": (ms - previous) / 1000})
        steps.append({"type": "keyboard", "key": key, "action": "press" if press else "release"})
        previous = ms
    return steps, dropped


def convert_midi_to_sheet(midi_path: str, out_path: str, base_note: int = 60,
                          skip_black: bool = False, song_name: str = None):
    """把本机 MIDI 文件转换为游戏乐谱，返回转换结果和忽略的音符数。"""
    if mido is None:
        return {"success": False, "message": "未安装 mido 库，请运行：pip install mido"}

    # 解析 MIDI
    try:
        note_list = _parse_midi(midi_path)
    except Exception as e:
        return {"success": False, "message": f"MIDI 解析失败：{e}"}

    if not note_list:
        return {"success": False, "message": "MIDI 中没有有效音符"}

    if type(base_note) is not int or not 0 <= base_note <= 127:
        return {"success": False, "message": "最低音应为 0 到 127 之间的整数。"}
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
    destination = Path(out_path)
    temp = None
    try:
        if destination.resolve() == Path(midi_path).resolve():
            return {"success": False, "message": "导出位置不能与原曲谱相同。"}
        destination.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile('w', encoding='utf-8', dir=destination.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(json.dumps(sheet, ensure_ascii=False, separators=(',', ':')))
        temp.replace(destination)
    except (OSError, TypeError, ValueError) as e:
        return {"success": False, "message": f"写文件失败：{e}"}
    finally:
        if temp:
            temp.unlink(missing_ok=True)

    msg = f"转换完成：{os.path.basename(out_path)}（{len(steps)} 步"
    if dropped:
        msg += f"，丢弃 {dropped} 个音符"
    msg += "）"
    return {"success": True, "steps": len(steps), "dropped": dropped,
            "out_path": out_path, "message": msg}
