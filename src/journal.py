"""奇想手账的只读统计。只保留工具页展示所需的字段。"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import islice
from datetime import datetime, timedelta, timezone
import json


CN = timezone(timedelta(hours=8))
CATALOG_URL = 'https://myl-api.nuanpaper.com/v1/strategy/main/suit/list'
RANKS = {8: '星冕', 5: '五星', 4: '四星', 3: '三星'}
MAX_SIZE = 16 * 1024 * 1024
UNKNOWN = '—'


def unpack_snapshot(data):
    """官网的手账正文为 Snappy raw block。限制解压大小和所有回拷范围。"""
    if not data or len(data) > MAX_SIZE:
        raise ValueError('手账大小异常')
    if data.lstrip().startswith(b'{'):
        try:
            return json.loads(data)
        except ValueError:
            # 123 字节的 Snappy 原文长度恰好也编码为左花括号。
            pass
    pos = 0

    def take(count):
        nonlocal pos
        if pos + count > len(data):
            raise ValueError('手账不完整')
        pos += count
        return data[pos-count:pos]

    size = 0
    for shift in range(0, 32, 7):
        value = take(1)[0]
        size |= (value & 127) << shift
        if value < 128:
            break
    else:
        raise ValueError('手账长度有误')
    if not 0 < size <= MAX_SIZE:
        raise ValueError('手账展开大小异常')
    output = bytearray()
    while pos < len(data):
        tag = take(1)[0]
        kind, n = tag & 3, tag >> 2
        if kind == 0:
            count = 1 + (n if n < 60 else int.from_bytes(take(n-59), 'little'))
            if len(output)+count > size:
                raise ValueError('手账长度有误')
            output.extend(take(count))
            continue
        if kind == 1:
            count = 4 + (n & 7)
            offset = ((tag & 224) << 3) + take(1)[0]
        else:
            count = 1 + n
            offset = int.from_bytes(take(2 if kind == 2 else 4), 'little')
        if not 0 < offset <= len(output) or len(output)+count > size:
            raise ValueError('手账内容有误')
        start = len(output)-offset
        block = output[start:start+count]
        output.extend((block*((count+offset-1)//offset))[:count])
    if len(output) != size:
        raise ValueError('手账不完整')
    return json.loads(output)


def number(value):
    if type(value) is int and 0 <= value < 10**16:
        return value
    if isinstance(value, str) and len(value) <= 16 and value.isdecimal():
        return int(value)


def sequence(value):
    return value if isinstance(value, list) else []


def records(value):
    return (v for v in sequence(value) if isinstance(v, dict))


def field(value, default):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return default
    return value if isinstance(value, type(default)) else default


def name(value):
    if isinstance(value, str):
        return ' '.join(value.split())[:90]
    for language in ('zh-cn', 'zh', 'en'):
        for entry in records(value):
            if entry.get('lang') == language and isinstance(entry.get('text'), str):
                return name(entry['text'])
    return ''


def shown(value):
    return UNKNOWN if value is None else str(value)


@dataclass(frozen=True)
class Report:
    total: int | None
    timestamp: int | None
    pools: list
    details: list
    outfits: list
    sparkles: list
    overview: list
    notes: str

    @property
    def summary(self):
        total = f'官方累计 {self.total:,} 抽' if self.total is not None else '未提供累计抽数'
        return f'{total}    ·    {len(self.pools)} 个有记录的卡池    ·    {len(self.details):,} 条明细'


def _pulls(value):
    if isinstance(value, dict):
        chunks = value.values()
    else:
        chunks = [value]
    unique, excluded = {}, set()
    bad = 0
    for chunk in chunks:
        for row in sequence(chunk):
            if not isinstance(row, dict):
                bad += 1
                continue
            pool, serial, rarity, item = (number(row.get(k)) for k in ('card_pool_id', 'pool_cnt', 'rarity', 'result'))
            if not pool or serial is None or not rarity or not item:
                bad += 1
                continue
            key = pool, serial+1
            interval = number(row.get({4: 'times_from_last_four_stars', 5: 'times_from_last_five_stars'}.get(rarity)))
            previous = unique.get(key)
            if previous:
                if previous[:2] != (rarity, item):
                    excluded.add(key)
                    continue
                if interval is None:
                    continue
            unique[key] = (rarity, item, interval+1 if interval is not None else None)
    pools = defaultdict(list)
    last_crown = {}
    for pool, index in sorted(unique):
        if (pool, index) in excluded:
            continue
        rarity, item, interval = unique[pool, index]
        if rarity == 8:
            interval = index-last_crown.get(pool, 0)
            last_crown[pool] = index
        pools[pool].append((index, rarity, item, interval))
    return pools, bad+len(excluded)


def _wardrobe(data, gm, catalog, pools):
    copies = Counter((pool, rarity, item) for pool, entries in pools.items()
                     for _, rarity, item, _ in entries)
    suits = {number(v) for v in sequence(data.get('suit_list'))} - {None, 0}
    owned = {number(v.get('item_id')) for v in records(gm.get('clothes'))}
    gifts = {(number(g.get('card_pool_id')), number(g.get('reward_rarity')),
              number(g.get('reward_item_id')), number(g.get('suit_round')))
             for g in records(data.get('cloth_random_box_list'))}
    names, parts, rows = {}, {}, []
    for suit in records(catalog.get('list')):
        pool, rank = number(suit.get('card_pool_id')), number(suit.get('level'))
        if not pool or not rank:
            continue
        banner = name(suit.get('card_pool_name')) or f'卡池 {pool}'
        names[pool] = banner
        title = name(suit.get('name')) or f'套装 {shown(number(suit.get("suit_id")))}'
        pieces = {}
        for part in records(field(suit.get('cloths'), [])):
            item = number(part.get('cloth_id'))
            if item:
                pieces[item] = name(part.get('display_type')) or str(item)
                parts[pool, item] = f'{title} · {pieces[item]}'
        if not pieces:
            continue
        first, second, given = set(), set(), 0
        for item in pieces:
            count = copies[pool, rank, item]
            for i, target in enumerate((first, second)):
                if (pool, rank, item, i) in gifts:
                    target.add(item)
                    given += 1
                elif count:
                    target.add(item)
                    count -= 1
        if number(suit.get('suit_id')) in suits:
            first.update(pieces)
        first.update(owned.intersection(pieces))
        evolutions = []
        for i in range(1, 4):
            evo = field(suit.get(f'evolutions{i}'), {})
            if number(evo.get('evolution_suit_id')) in suits:
                evolutions.append(name(evo.get('evolution_suit_name')) or f'进化 {i}')
        total = len(pieces)
        missing = '、'.join(part for key, part in pieces.items() if key not in first)
        rows.append((title, RANKS.get(rank, str(rank)), f'{len(first)}/{total}', f'{len(second)}/{total}',
                     banner, missing or '已集齐', '、'.join(evolutions) or UNKNOWN, given))
    return names, parts, rows


def _sparkles(data, catalog):
    if not isinstance(data.get('magic_ball_list'), list):
        return []
    collected = {(number(v.get('magic_ball_id')), number(v.get('magic_ball_color')))
                 for v in records(data.get('magic_ball_list'))}
    groups = defaultdict(lambda: defaultdict(set))
    for item in records(catalog.get('magic_ball_item_list')):
        key, part = number(item.get('suit_flag')), number(item.get('flag'))
        if not key or not part:
            continue
        colors = {number(c.get('flag')) for c in records(item.get('color_icons'))} - {None}
        groups[key][number(item.get('position_type'))].update((part, color) for color in colors)
    rows = []
    for suit in records(catalog.get('magic_ball_suit_list')):
        parts = groups.get(number(suit.get('flag')))
        if not parts:
            continue
        all_colors = set().union(*parts.values())
        if all_colors:
            def progress(colors):
                return f'{len(collected & colors)}/{len(colors)}' if colors else UNKNOWN
            rows.append((name(suit.get('name')), progress(all_colors),
                         *(progress(parts.get(k)) for k in (1, 2, 3)), len(all_colors-collected)))
    return rows


def _time(value):
    if value and 0 < value < 4102444800:
        return datetime.fromtimestamp(value, CN).strftime('%Y-%m-%d %H:%M')


def overview(gm, data):
    rows = []

    def add(group, label, value, total=None):
        if value is not None:
            rows.append((group, label, f'{value}/{total}' if total else str(value)))

    add('日程', '手账更新时间（北京时间）', _time(number(gm.get('timestamp'))))
    add('日程', '活跃能量', number(gm.get('energy')), 350)
    add('日程', '朝夕心愿', number(gm.get('daily_task')), 500)
    for i, entry in enumerate(islice(records(gm.get('dispatch')), 4), 1):
        start = number(entry.get('start_time'))
        hours = {1: 4, 2: 8, 3: 12, 4: 20}.get(number(entry.get('spend_time')))
        if start and hours:
            add('挖掘', f'队列 {i} · {hours} 小时，到期时间', _time(start+hours*3600))
    add('收集', '服装', number(gm.get('cloth_num')), number(gm.get('cloth_max')))
    add('收集', '大喵斗篷', number(gm.get('momo_num')), number(gm.get('momo_max')))
    add('收集', '设计图', number(gm.get('designdrawing_num')))
    add('奇迹之冠', '搭配赛', number(gm.get('permanent_tower')), 15)
    add('奇迹之冠', '争锋赛', number(gm.get('periodic_tower')), 8)
    add('账号', '累计登录天数', number(data.get('login_days')))
    seconds = number(data.get('total_play_time'))
    if seconds is not None:
        add('账号', '游戏时长', f'{seconds/3600:.2f} 小时')
    def counts(key):
        return {number(v.get('item_id')): number(v.get('count')) for v in records(gm.get(key))}
    currency = counts('currency_count')
    acquired = counts('currency_total_acquired')
    add('探索', '奇想星', currency.get(8, number(gm.get('whimsystar_num'))), number(gm.get('whimsystar_max')))
    add('探索', '灵感露珠', currency.get(7, number(gm.get('dew_num'))), number(gm.get('dew_max')))
    add('探索', '流转之柱', number(gm.get('pillar_num')))
    add('伊赞之土', '奇想星', currency.get(25))
    add('伊赞之土', '灵感露珠', currency.get(24))
    add('西西亚', '奇想星', acquired.get(45))
    add('西西亚', '灵感露珠', acquired.get(44))
    return rows


def report(book, catalog):
    if not isinstance(book, dict) or not isinstance(catalog, dict):
        raise ValueError('没有可用手账')
    if book.get('flag', 0) not in (0, '0'):
        raise ValueError('手账尚未同步')
    data = book.get('info_from_self') or {}
    gm = book.get('info_from_gm') or {}
    if not isinstance(data, dict) or not isinstance(gm, dict):
        raise ValueError('手账格式有变')
    pulls, skipped = _pulls(data.get('gacha_list'))
    names, parts, outfits = _wardrobe(data, gm, catalog, pulls)
    sparkles, metrics = _sparkles(data, catalog), overview(gm, data)
    total = number(gm.get('draw_num'))
    if not (pulls or metrics or total is not None or sparkles or any(row[-1] for row in outfits)
            or any(number(v) for v in sequence(data.get('suit_list')))
            or any(number(v.get('item_id')) for v in records(gm.get('clothes')))):
        raise ValueError('手账没有有效数据')
    if not (pulls or any(isinstance(data.get(key), list) for key in ('suit_list', 'cloth_random_box_list'))
            or isinstance(gm.get('clothes'), list)):
        outfits = []
    pools, details, notes = [], [], []
    gaps = 0
    for pid, entries in sorted(pulls.items(), reverse=True):
        banner = names.get(pid, f'卡池 {pid}')
        counts = Counter(rank for _, rank, _, _ in entries)
        highest = entries[-1][0]
        gaps += highest-len(entries)
        pools.append((banner, highest, len(entries), *(counts[k] for k in RANKS), highest-len(entries), pid))
        for index, rank, item, interval in reversed(entries):
            details.append((banner, index, RANKS.get(rank, f'{rank} 星'), parts.get((pid, item), str(item)),
                            interval if interval is not None else UNKNOWN, pid))
    if not catalog.get('list'):
        notes.append('套装目录暂时不可用，先按编号显示。')
    if gaps or (total is not None and len(details) != total):
        notes.append('部分抽数缺少明细，星级只统计手账列出的记录。')
    if skipped:
        notes.append(f'跳过 {skipped} 条缺失或冲突的记录。')
    return Report(total, number(gm.get('timestamp')), pools, details, outfits, sparkles, metrics, ''.join(notes))
