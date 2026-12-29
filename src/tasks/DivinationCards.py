"""真真占卜。按当前的牌色找连片，逐张展开会触发的灵技。"""
from typing import NamedTuple

import cv2
import numpy as np

from src.tasks.GameFrame import resize_bgr


class Card(NamedTuple):
    color: int
    sign: str


POSITIONS = tuple((row, col) for row in range(6) for col in range(6))
DIRECTIONS = {'up': (-1, 0), 'down': (1, 0), 'left': (0, -1), 'right': (0, 1)}
HUES = (14, 93, 106, 134, 172)
Y, X = np.mgrid[-30:31, -30:31]
RING = np.mgrid[-42:43, -42:43]
SAMPLE = (RING**2).sum(axis=0) > 36**2


def center(pos):
    row, col = pos
    return round(456.3 + col*103.5), round(166.3 + row*103.5)


def _sign(face):
    b, g, r = cv2.split(face.astype(np.int16))
    if ((g > 125) & (g > b+24) & (r < g+6)).sum() > 400:
        return 'plant'
    if ((b > 185) & (r+20 < b) & (g+20 < b)).sum() > 174:
        return 'insight'
    bright = (r > 170) & (g > 140) & (b > 85) & (r >= b-4)
    count = bright.sum()
    if count < 360 or (count < 580 and bright[(abs(X) > 6) & (abs(Y) > 6)].sum() > 175):
        return 'thread'
    middle = bright[abs(X)+abs(Y) < 9].sum()
    if count < 530 and middle < 58:
        return 'double'
    if 697 <= count <= 910 and middle >= 85:
        return 'cross'
    if count < 697:
        horizontal = bright[:, :21].sum() + bright[:, 40:].sum()
        vertical = bright[:21, :].sum() + bright[40:, :].sum()
        if max(horizontal, vertical) > 278:
            return 'row' if horizontal > vertical else 'column'
        # 单箭头的尾端最窄，尖端两侧有翼。
        wings = [bright[(v > 0) & (abs(u) > 5)].sum()
                 for u, v in ((Y, -X), (Y, X), (X, -Y), (X, Y))]
        return ('right', 'left', 'down', 'up')[int(np.argmin(wings))]
    if middle < 20:
        return 'square'
    if middle < 91:
        return 'extra'
    return 'bling'


def read_cards(frame):
    if frame is None or frame.size == 0:
        return None
    image = resize_bgr(frame, (1430, 804))
    cards = {}
    for pos in POSITIONS:
        x, y = center(pos)
        patch = image[y-42:y+43, x-42:x+43]
        bgr = np.median(patch[SAMPLE], axis=0).astype(np.uint8)
        hue, sat, value = map(int, cv2.cvtColor(bgr[None, None, :], cv2.COLOR_BGR2HSV)[0, 0])
        color = min(HUES, key=lambda h: abs(h-hue))
        if 155 < value and int(bgr[0]) > 190 and int(bgr[2])+14 < int(bgr[0]):
            cards[pos] = Card(-1, 'crystal')
            continue
        # 鼠标悬停会把整组牌染成亮金色，动画、提示框或残缺牌面均需等候。
        if not (81 <= value <= 162 and 60 <= sat <= 168 and abs(color-hue) <= 6):
            return None
        cards[pos] = Card(color, _sign(image[y-30:y+31, x-30:x+31]))
    if sum(card.sign == 'crystal' for card in cards.values()) > 1:
        return None
    return cards


def groups(cards):
    seen = set()
    for pos, current in cards.items():
        if pos in seen:
            continue
        group = {pos}
        todo = [pos]
        while todo:
            y, x = todo.pop()
            for dy, dx in DIRECTIONS.values():
                other = y+dy, x+dx
                if other in cards and other not in group and cards[other].color == current.color:
                    group.add(other)
                    todo.append(other)
        seen.update(group)
        if len(group) >= 2:
            yield group


def _targets(pos, sign):
    y, x = pos
    if sign in DIRECTIONS:
        dy, dx = DIRECTIONS[sign]
        return {(y+dy, x+dx)}
    if sign == 'row':
        return {(y, col) for col in range(6)}
    if sign == 'column':
        return {(row, x) for row in range(6)}
    if sign == 'cross':
        return _targets(pos, 'row') | _targets(pos, 'column')
    if sign == 'square':
        return {(i, j) for i in range(y-1, y+2) for j in range(x-1, x+2)}
    return set()


def chain(cards, start):
    todo = set(start)
    used = set()
    while todo:
        pos = todo.pop()
        if pos in used or pos not in cards:
            continue
        used.add(pos)
        todo.update(_targets(pos, cards[pos].sign))
    return used


def choose(cards, skills=(), unlocked=False):
    """返回本次要用的局内灵技、点选位置和预计解读张数。"""
    choices = []
    for pos, card in cards.items():
        if card.sign == 'crystal':
            return '', pos, 1

    def consider(skill, pos, start):
        hits = chain(cards, start)
        signs = [cards[p].sign for p in hits]
        multiplier = 2 if 'double' in signs else 1
        prizes = sum(s in ('plant', 'bling', 'thread') for s in signs)
        bonuses = (prizes*(1.6 if unlocked else .28) + signs.count('insight')*.55)*multiplier
        score = len(signs) + bonuses + 4*signs.count('extra')
        choices.append((score, len(signs), skill, pos))

    # 大灵技使用的启示只在本局内有效，不占用剩余解读次数。
    for skill in skills:
        for pos in POSITIONS:
            if (skill == 'row' and pos[1]) or (skill == 'column' and pos[0]):
                continue
            consider(skill, pos, _targets(pos, skill))
    if not choices:
        for group in groups(cards):
            consider('', min(group), group)
    if choices:
        _, total, skill, pos = max(choices)
        return skill, pos, total
