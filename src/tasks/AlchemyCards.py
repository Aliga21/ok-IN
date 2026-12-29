"""「炼金」大师牌的一回合。记分、用料和炼金筹只在牌局中有效。"""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from src.tasks.GameFrame import resize_bgr


# 蓝、绿、红。每回合左边五组牌都只能换一次，底排的单张可重复换。
RAW = ((421, 162), (597, 162), (245, 338), (421, 338), (597, 338),
       (245, 548), (421, 548), (597, 548))
BREWS = ((956, 254), (1123, 254), (873, 534), (1040, 534), (1207, 534))
SINGLE = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


@dataclass(frozen=True)
class Brew:
    slot: int
    points: int
    cost: tuple
    double_next: bool = False
    bonus: bool = False
    doubled: bool = False


def supplies(need, packs, free=False):
    """穷举最多 32 个组合，用单张补齐，优先少花筹、少点牌。"""
    if not any(need):
        return 0, ()
    best = None
    for size in range(len(packs)+1):
        for group in combinations(packs.items(), size):
            missing = [max(0, n-sum(p[i] for _, p in group)) for i, n in enumerate(need)]
            spent = sum(2+sum(p) for _, p in group) + 3*sum(missing)
            order = sorted(group, key=lambda item: -sum(item[1])) if free else group
            actions = tuple(slot for slot, _ in order) + tuple(i+5 for i, n in enumerate(missing) for _ in range(n))
            discount = 2+sum(order[0][1]) if free and group else (3 if free and actions else 0)
            candidate = (spent-discount, len(actions), -discount, actions)
            if best is None or candidate < best:
                best = candidate
    return best[0], best[-1]


def choose(stock, packs, brews, free=False):
    """选本回合能负担的最高分组合。每一步都要重新看牌，奖励原料直接算进下一次。"""
    money, *owned = stock
    best = None
    for size in range(1, len(brews)+1):
        for group in combinations(brews, size):
            need = tuple(max(0, sum(b.cost[i] for b in group)-n) for i, n in enumerate(owned))
            if sum(need)*5 > 3*(money + (5 if free else 0)):
                continue
            price, orders = supplies(need, packs, free)
            if price > money:
                continue
            normal = sorted((b for b in group if not b.double_next), key=lambda b: (-b.points, not b.bonus))
            doublers = [b for b in group if b.double_next]
            doubled = bool(normal and normal[0].doubled)
            if doubled and doublers:
                continue
            if doubled:
                points = normal[0].points + sum(b.points//2 for b in normal[1:])
            else:
                points = sum(b.points for b in group) + sum(b.points for b in normal[:len(doublers)])
            score = (points, -price, sum(b.bonus for b in group), -len(orders))
            if best is None or score > best[0]:
                first = (doublers or normal)[0]
                # 能直接做的先做，药剂附送的原料可能正好够下一张。
                if not doublers and not doubled:
                    ready = [b for b in normal if all(n >= c for n, c in zip(owned, b.cost))]
                    first = (ready or normal)[0]
                shortage = [max(0, c-n) for n, c in zip(owned, first.cost)]
                move = ('brew', first.slot)
                if free and orders:
                    move = ('raw', orders[0])
                elif any(shortage):
                    for slot in orders:
                        pack = packs[slot] if slot < 5 else SINGLE[slot-5]
                        if any(a and b for a, b in zip(pack, shortage)):
                            move = ('raw', slot)
                            break
                best = score, move
    if best:
        return best[1]
    # 这次即使没牌可做，免费的原料仍会保留到下个回合。
    if free:
        options = {**packs, **dict(enumerate(SINGLE, 5))}
        return 'raw', max(options, key=lambda i: (sum(options[i]), -sum(n*m for n, m in zip(owned, options[i]))))
    return None


def board(frame):
    return resize_bgr(frame, (1430, 804))


def _shape(mask):
    crop = mask[tuple(slice(k.min(), k.max()+1) for k in np.nonzero(mask))]
    return cv2.resize(crop.astype('float32'), (14, 22), interpolation=cv2.INTER_AREA)


@lru_cache(maxsize=1)
def _digits():
    # 仅比对数字的笔画。把已安装字体缩到与角标相同的大小，兼容窗口缩放。
    samples = []
    for font_name in ('segoeui.ttf', 'calibri.ttf', 'tahoma.ttf', 'cambria.ttc', 'times.ttf', 'arial.ttf', None):
        try:
            font = ImageFont.truetype(font_name, 46) if font_name else ImageFont.load_default(size=46)
        except OSError:
            continue
        for digit in '0123456789':
            tile = Image.new('L', (64, 70))
            ImageDraw.Draw(tile).text((6, 0), digit, 255, font)
            samples.append(_shape(np.asarray(tile) > 115))
    return np.array(samples)


def _number(mask, height):
    parts = [tuple(p[:4]) for p in cv2.connectedComponentsWithStats(mask.astype('uint8'))[2][1:]
             if .75*height <= p[3] <= 1.2*height and .17*height < p[2] <= height]
    if not 1 <= len(parts) <= 2:
        return None
    value = 0
    for x, y, w, h in sorted(parts):
        if w <= .31*h:
            value = 10*value+1
            continue
        glyph = _shape(mask[y:y+h, x:x+w])
        errors = np.mean(abs(_digits()-glyph), axis=(1, 2))
        if errors.min() > .31:
            return None
        value = 10*value+int(errors.argmin()) % 10
    return value


def inventory(image):
    stock = []
    for x in (606, 700, 773, 846):
        area = image[726:747, x-11:x+11].min(axis=2)
        n = _number(area > 168, 15)
        if n is None:
            return None
        stock.append(n)
    return tuple(stock)


def materials(image):
    packs = {}
    for i, (x, y) in enumerate(RAW[:5]):
        part = image[y-51:y+52, x-60:x+60]
        h, s, v = cv2.split(cv2.cvtColor(part, cv2.COLOR_BGR2HSV))
        colors = ((h > 84) & (h < 112), (h > 36) & (h < 72), (h < 9) | (h > 171))
        counts = []
        for c in colors:
            mask = (c & (v > 100) & (s > 115)).astype('uint8')
            regions = cv2.connectedComponentsWithStats(mask)[2][1:]
            # 左上角有时会额外标注蓝色的「补」字。
            counts.append(sum(1 for a, b, w, h, count in regions
                              if count > 117 and not (a+w/2 < 21 and b+h/2 < 23)))
        if sum(counts) in (2, 3):
            packs[i] = tuple(counts)
    return packs


def free_material(image):
    """免费时单张三处价格同时变成绿色的 0。"""
    for x, _ in RAW[5:]:
        b, g, r = cv2.split(image[610:645, x+3:x+26].astype('int16'))
        if np.count_nonzero((g > r+30) & (g > b+45) & (g > 118)) < 46:
            return False
    return True


def _recipe(image, x, y):
    # 费用由一到三种原料组成。缺料时数字为红色，够用时为白色。
    area = image[y+79:y+116, x-69:x+69]
    b, g, r = cv2.split(area.astype('int16'))
    white = (b > 126) & (g > 151) & (r > 157) & (g-r < 26)
    red = (r > 142) & (r-g > 26) & (r-b > 41)
    numbers = white | red
    tint = [(b-g > 30) & (b-r > 90), (g-b > 33) & (g-r > 10), red]
    for offsets in ((32, 81, 130), (56, 107), (81,)):
        if len(offsets) == 1 and numbers[10:, :43].sum() > 20:
            continue
        cost = [0, 0, 0]
        for pos in offsets:
            edge = pos-12
            ingredient = np.s_[:, edge-19:edge]
            hist = [int(np.count_nonzero(m[ingredient])) for m in tint]
            index = int(np.argmax(hist))
            if hist[index] < 14 or cost[index]:
                break
            digit = _number(numbers[:, pos-9:pos+9], 20)
            if digit not in (1, 2, 3, 4, 5):
                break
            cost[index] = digit
        else:
            return tuple(cost)
    return None


def recipes(image):
    cards = []
    for i, (x, y) in enumerate(BREWS):
        area = image[y-24:y+26, x-10:x+58]
        if area.mean() < 140:
            continue
        b, g, r = cv2.split(area.astype('int16'))
        green = (g-r > 42) & (g-b > 49) & (r < 160)
        points = _number(((r < 105) & (b < 111) & (g < 105)) | green, 31)
        cost = _recipe(image, x, y)
        if cost is None or not points or points > 50:
            continue
        text = image[y+26:y+61, x-64:x+64]
        bonus = bool((text.max(axis=2) < 143).mean() > .018)
        boosted = bool(green.sum() > 65)
        cards.append(Brew(i, points, cost, points == 1 and bonus and cost == (1, 1, 1), bonus, boosted))
    return cards


def gold(image):
    h, s, v = cv2.split(cv2.cvtColor(image, cv2.COLOR_BGR2HSV))
    return ((h > 9) & (h < 27) & (v > 193) & (s > 71)).astype('uint8')


def active(image):
    return gold(image[400:436, 1260:1403]).mean() > .55


def confirmation(image, move):
    kind, slot = move
    x, y = (RAW if kind == 'raw' else BREWS)[slot]
    cx = x+191 if kind == 'raw' else x-134
    cy = y+6 if kind == 'raw' else y-29
    area = image[cy-100:cy+100, cx-83:cx+83]
    for a, b, w, h, count in cv2.connectedComponentsWithStats(gold(area))[2][1:]:
        if 41 <= w <= 56 and 41 <= h <= 56 and count > 1020:
            return True
    return False
