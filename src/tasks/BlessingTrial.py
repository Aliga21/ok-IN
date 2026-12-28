"""朝夕心愿和剩余体力共用的祝福闪光选关与快速挑战。"""
import re

from src.tasks import MaterialEscalation as materials
from src.tasks.BlessingRecovery import OVERFLOW
from src.tasks.DailyActivities import BLESSING_REALM, ENERGY, REWARD, TITLE

WISH_STAGE = 'Wish Eureka Stage'
ENERGY_STAGE = 'Energy Eureka Stage'
ENERGY_USE = 'Remaining Energy Use'
AUTO = '最新可快速挑战'
BY_NAME = '按名称指定'
BY_INDEX = '从下往上数'
ESCALATE = '素材激化'
EUREKA = '祝福闪光'
KEEP = '保留剩余体力'
COST = 40
LIST = (.035, .14, .445, .965)
DETAIL = (.45, .10, .97, .36)
QUICK = (.49, .84, .76, .98)
BUTTON = (.48, .60, .71, .74)
LOCKED = re.compile(r'未解锁|暂未开启|尚未开启|未开放|未通关|通关后解锁|不可快速挑战|\blocked\b|not yet unlocked|not cleared', re.I)
QUICK_LABEL = re.compile(r'^(?:开始)?快速挑战$|^Quick Challenge$', re.I)
INJECT = ['注入活跃能量', 'Infuse Vital Energy']
STAGE = re.compile(r'^.{2,36}(?:试炼|Trial)$', re.I)
PRICE = re.compile(r'(?:消耗|花费)\s*(\d+)\s*点?活跃能量.{0,10}?(?:领取|获取|获得|换取)\s*(?:奖励)?\s*(\d+)\s*次|spend\s*(\d+)\s*vital energy.{0,12}?(\d+)\s*(?:times|rewards?)', re.I)


def configure(task):
    for key in (WISH_STAGE, ENERGY_STAGE):
        name, index = key + ' Name', key + ' Index'
        task.default_config.update({key: AUTO, name: '', index: 1})
        task.config_type[key] = {
            'type': 'drop_down', 'options': [AUTO, BY_NAME, BY_INDEX],
            'sub_configs': {AUTO: [], BY_NAME: [name], BY_INDEX: [index]},
        }
        task.config_type[index] = {'min': 1, 'max': 99}
    task.default_config[ENERGY_USE] = ESCALATE
    task.config_type[ENERGY_USE] = {
        'type': 'drop_down', 'options': [ESCALATE, EUREKA, KEEP],
        'sub_configs': {ESCALATE: [materials.PRODUCT, materials.FILTER], EUREKA: [ENERGY_STAGE], KEEP: []},
    }


def stage_name(text):
    text = re.sub(r"""[\s“”‘’"'「」『』]+""", '', text).casefold()
    text = re.sub(r'[·（(【]?(?:简单|普通|困难|easy|normal|hard)[）)】]?$', '', text)
    return text if STAGE.fullmatch(text) else ''


def visible_stages(task):
    rows = []
    for box in sorted(task.ocr(*LIST), key=lambda b: b.y, reverse=True):
        name = stage_name(box.name)
        if name and name not in ('魔物试炼', '祝福闪光试炼'):
            rows.append((name, box))
    return rows


def signature(rows):
    return [(name, round(box.y / 12)) for name, box in rows]


def candidates(task, key):
    """连续两次滚动都不再移动才能确定末尾。按页重读，避免使用已滚出画面的条目。"""
    mode = task.config.get(key, AUTO)
    target = task.config.get(key + ' Name', '').strip()
    index = task.config.get(key + ' Index', 1)
    if mode == BY_NAME and target and not stage_name(target):
        target += '试炼'
    if (mode not in (AUTO, BY_NAME, BY_INDEX) or (mode == BY_NAME and not stage_name(target))
            or (mode == BY_INDEX and (type(index) is not int or not 1 <= index <= 99))):
        task.log_warning('请检查祝福闪光关卡设置，本次已跳过。')
        return

    previous, still = None, 0
    for _ in range(16):
        if not task.ocr(*TITLE, match=BLESSING_REALM):
            return
        rows = visible_stages(task)
        current = signature(rows)
        still = still + 1 if current and current == previous else 0
        if still >= 2:
            break
        previous = current
        task.scroll_relative(.23, .48, -5)
        task.sleep(.55)
    else:
        task.log_warning('未能确认祝福闪光列表底部，已跳过。')
        return

    seen = set()
    for _ in range(24):
        for name, _box in rows:
            if name in seen:
                continue
            seen.add(name)
            if mode == BY_INDEX and len(seen) != index:
                continue
            if mode == BY_NAME and name != stage_name(target):
                continue
            if not task.ocr(*TITLE, match=BLESSING_REALM):
                return
            matches = [box for label, box in visible_stages(task) if label == name]
            if len(matches) != 1:
                return
            yield name, matches[0]
            if mode != AUTO:
                return
        if not task.ocr(*TITLE, match=BLESSING_REALM):
            return
        previous = signature(rows)
        task.scroll_relative(.23, .48, 2)
        task.sleep(.55)
        rows = visible_stages(task)
        if not rows or signature(rows) == previous:
            return


def selected(task, name):
    names = {stage_name(box.name) for box in task.ocr(*DETAIL)}
    return names - {''} == {name}


def energy(task):
    boxes = task.ocr(.865, .012, .997, .095, match=ENERGY)
    match = ENERGY.fullmatch(boxes[0].name) if len(boxes) == 1 else None
    return int(match[1]) if match and int(match[1]) <= 350 else None


def open_quick(task, name):
    if task.ocr(*BUTTON, match=INJECT) or not selected(task, name) or task.ocr(.45, .72, .99, .99, match=LOCKED):
        return False
    if not task._activity_click(QUICK, QUICK_LABEL, timeout=2, delay=.8):
        return False
    return bool(task.wait_ocr(*BUTTON, match=INJECT, time_out=3))


def choose_stage(task, key):
    for name, box in candidates(task, key):
        if task.ocr(*BUTTON, match=INJECT):
            break
        task.click_box(box, after_sleep=.65)
        if not task.wait_until(lambda: selected(task, name), time_out=2):
            continue
        if open_quick(task, name):
            return name
        if task.ocr(*BUTTON, match=INJECT) or not task.ocr(*TITLE, match=BLESSING_REALM):
            break
    task.log_warning('未找到符合设置且能快速挑战的祝福闪光关卡。')
    return None


def single_cost(task):
    text = ''.join(b.name for b in sorted(task.ocr(.32, .53, .69, .635), key=lambda b: b.x))
    matches = PRICE.findall(text)
    return (len(matches) == 1 and tuple(int(v) for v in matches[0] if v) == (COST, 1)
            and not re.search(r'补充|恢复|购买|replenish|refill|purchase', text, re.I))


def challenge(task, *, remaining, allow_cleanup):
    key = ENERGY_STAGE if remaining else WISH_STAGE
    status = '剩余体力' if remaining else '祝福闪光幻境'
    if getattr(task, '_blessing_pending', False):
        task.info_set(status, '上次挑战结果未确认，已停止')
        return False
    if not remaining and task.ocr(.15, .10, .85, .55, match=OVERFLOW):
        return task._retry_blessing_after_cleanup(allow_cleanup)
    if not task.ocr(*TITLE, match=BLESSING_REALM) and not task._open_blessing_realm():
        return False
    if task.ocr(*BUTTON, match=INJECT):
        task.log_warning('已有挑战确认框，未操作。')
        return False
    available = energy(task)
    if available is None or available < COST:
        task.info_set(status, '体力不足或未确认，已跳过')
        return False
    name = choose_stage(task, key)
    if not name:
        task.info_set(status, '没有可快速挑战的关卡')
        return False

    done = 0
    limit = available // COST if remaining else 1
    for _ in range(limit):
        if done:
            if not task.wait_ocr(*TITLE, match=BLESSING_REALM, time_out=5):
                break
            if not task.wait_until(lambda: energy(task) == available - done * COST, time_out=4):
                task.log_warning('未确认体力变化，已停止继续挑战。')
                break
            if not open_quick(task, name):
                break
        if not task.wait_until(lambda: single_cost(task), time_out=4):
            task.log_warning('未确认本次只消耗40体力挑战1次，已取消。')
            task._activity_click((.29, .60, .5, .74), ['取消', 'Cancel'], timeout=1)
            break
        if not task._activity_click(BUTTON, INJECT, delay=1):
            break
        task._blessing_pending = True
        if not task.wait_ocr(.25, .08, .78, .40, match=REWARD, time_out=10):
            if task.ocr(.15, .10, .85, .55, match=OVERFLOW) and not remaining:
                task._blessing_pending = False
                return task._retry_blessing_after_cleanup(allow_cleanup)
            task.log_warning('祝福闪光奖励未确认，本次不再重复提交。')
            break
        task._blessing_pending = False
        done += 1
        task.info_set(status, f'{name} 已完成{done}次，消耗{done * COST}体力')
        task.send_key('f', down_time=.12, after_sleep=1)
        if task.ocr(.25, .08, .78, .40, match=REWARD):
            task.click_relative(.50, .75, after_sleep=1)
            if task.ocr(.25, .08, .78, .40, match=REWARD):
                break
    return done > 0
