import re
from dataclasses import dataclass

TITLE = (0.04, .011, .32, .095)
PRODUCTS = ('噗灵', '丝线', '闪亮泡泡')
PRODUCT = '素材激化产物'
FILTER = 'Material Filter'
PIECES = 'Minimum Material Count'
WEIGHT = 'Minimum Material Weight'
LEGACY = '超过 500 件或 500 kg'
FILTERS = {
    LEGACY: [],
    '只用计件材料': [PIECES],
    '只用称重材料': [WEIGHT],
    '件数或重量达标': [PIECES, WEIGHT],
}
DEFAULTS = {PRODUCT: PRODUCTS[0], FILTER: LEGACY, PIECES: 1000, WEIGHT: 100}
MAX_STOCK = 99999999
# 小数缺少重量单位时不能按件数使用。
COUNT = re.compile(r'^\s*(?:\d+(?:\.\d+)?\s*kg|\d+)\s*$', re.I)


@dataclass(frozen=True)
class MaterialRule:
    mode: str = LEGACY
    pieces: int = DEFAULTS[PIECES]
    weight: int = DEFAULTS[WEIGHT]

    def valid(self):
        return self.mode in FILTERS and all(
            type(value) is int and 1 <= value <= MAX_STOCK
            for value in (self.pieces, self.weight)
        )

    def accepts(self, count, box):
        if self.mode == LEGACY:
            return count > 500
        if box.name.strip().lower().endswith('kg'):
            return WEIGHT in FILTERS[self.mode] and count >= self.weight
        return PIECES in FILTERS[self.mode] and count >= self.pieces

    def description(self, translate=lambda text: text):
        if self.mode == LEGACY:
            return translate(self.mode)
        limits = {PIECES: translate('≥ {pieces} 件').format(pieces=self.pieces),
                  WEIGHT: translate('≥ {weight} kg').format(weight=self.weight)}
        parts = [limits[key] for key in FILTERS[self.mode]]
        return (translate('{first} 或 {second}').format(first=parts[0], second=parts[1])
                if len(parts) == 2 else parts[0])


def first_abundant(values, rule=MaterialRule()):
    ordered = sorted(values, key=lambda item: (round(item[1].y / 35), item[1].x))
    return next((item for item in ordered if rule.accepts(*item)), None)


def material_counts(task):
    task.move_relative(.60,.10)
    task.sleep(.35)  # 关闭鼠标悬停材料说明，避免遮挡数字。
    # 只取库存格下沿的数量，不取右侧余额和预期收益。
    values = []
    for box in task.ocr(.04,.12,.54,.87, match=COUNT):
        text = box.name.strip().lower()
        if not COUNT.fullmatch(text):
            continue
        count = float(text.removesuffix('kg'))
        if count > 0:
            values.append((count, box))
    return values


def escalate_remaining(task):
    settings = {**DEFAULTS, **task.config}
    product = settings[PRODUCT]
    rule = MaterialRule(settings[FILTER], settings[PIECES], settings[WEIGHT])
    if product not in PRODUCTS or not rule.valid():
        task.info_set('素材激化', task.tr('兑换设置有误，已跳过'))
        return False
    if not task.ocr(*TITLE, match=['素材激化']):
        at_table = task.ocr(.35,.20,.75,.55, match=re.compile('打开素材激化台'))
        if not at_table and not task.ocr(*TITLE, match=['素材激化幻境']):
            if not task._open_calendar():
                return False
            task.click_relative(.59,.205, after_sleep=.8)
            if not task.wait_ocr(*TITLE, match=['幻境挑战'], time_out=5):
                return False
            if not task._find_realm_entry(['素材激化幻境'], area=(.04,.12,.96,.88)):
                return False
        if task.ocr(*TITLE, match=['素材激化幻境']):
            if not task._activity_click((.45,.75,.98,.98), re.compile(r'^(前往|进入|挑战|进入幻境)$'), delay=1):
                return False
        if not task.wait_ocr(0,0,1,1, match=['对话', '打开素材激化台'], time_out=20):
            task.send_key('w', down_time=.8, after_sleep=.7)
        if not task.wait_ocr(0,0,1,1, match=['对话', '打开素材激化台'], time_out=5):
            return False
        task.send_key('f', down_time=.12, after_sleep=1)
        if not task._activity_click((.45,.2,.95,.85), [product], timeout=6):
            return False
    if not task.wait_ocr(*TITLE, match=['素材激化'], time_out=6):
        return False
    if not task.wait_ocr(.65,.2,.9,.38, match=[product], time_out=5):
        return skip_escalation(task, task.tr('未确认兑换目标为{product}').format(product=task.tr(product)))
    energy = task.wait_ocr(.88,.015,.96,.08, match=re.compile(r'\d+\s*/\s*350'), time_out=5)
    available = int(re.search(r'\d+', energy[0].name)[0]) if energy else 0
    if available < 10:
        return skip_escalation(task, task.tr('剩余体力不足或未确认'))
    task.scroll_relative(.30,.45, 200)
    task.sleep(.8)
    chosen, seen = None, set()
    for page in range(40):
        if not task.ocr(*TITLE, match=['素材激化']):
            return False
        values = material_counts(task)
        signature = tuple(sorted((b.name.strip().lower(), round(b.x/40), round(b.y/40)) for _, b in values))
        if not values or signature in seen:
            break
        seen.add(signature)
        chosen = first_abundant(values, rule)
        if chosen is not None:
            break
        task.scroll_relative(.30,.45,-8)
        task.sleep(.6)
    if chosen is None:
        return skip_escalation(task, task.tr('未找到库存{limit}的材料').format(limit=rule.description(task.tr)))
    task.log_info(task.tr('用库存为 {name} 的材料兑换{product}。').format(name=chosen[1].name, product=task.tr(product)))
    task.click_box(chosen[1], after_sleep=.8)
    if not task.wait_ocr(.3,.25,.7,.45, match=['选择材料'], time_out=4):
        return False
    task.click_relative(1122/1920, 470/1080, after_sleep=.6)  # 已观察到的最右侧最大值按钮。
    costs = task.ocr(.56,.56,.61,.60, match=re.compile(r'^\d+$'))
    cost = int(costs[0].name) if len(costs) == 1 else 0
    if not 0 < cost <= available:
        task.log_warning(task.tr('激化最大数量的体力开销未核验，未确认。'))
        return False
    if not task._activity_click((.50,.63,.65,.71), ['确认'], delay=.8):
        return False
    task.log_info(task.tr('素材激化已核验：{product}，剩余体力{available}，本次消耗{cost}。').format(
        product=task.tr(product), available=available, cost=cost))
    if not task._activity_click((.70,.82,.91,.92), ['激化材料'], delay=1):
        return False
    return finish_escalation(task, product, cost)


def finish_escalation(task, product, cost):
    # 激化动画实测超过8秒；提交后只等待结算，不能重复消耗。
    if not task.wait_ocr(.2,.08,.8,.45, match=['恭喜获得'], time_out=35):
        task.log_warning(task.tr('激化已提交但未确认结算，请检查奖励；本次不重复提交。'))
        return False
    task.send_key('f', down_time=.12, after_sleep=1)
    if not task.wait_ocr(*TITLE, match=['素材激化'], time_out=5):
        return False
    if cost is None:
        task.info_set('素材激化', task.tr('{product}：已激化，奖励已核验').format(product=task.tr(product)))
    else:
        task.info_set('素材激化', task.tr('{product}：已激化，消耗{cost}体力').format(
            product=task.tr(product), cost=cost))
    return leave_escalation(task)


def skip_escalation(task, reason):
    task.info_set('素材激化', task.tr('{reason}，已跳过').format(reason=reason))
    leave_escalation(task)
    return False


def leave_escalation(task):
    if task.ocr(*TITLE, match=['素材激化']):
        task.send_key('esc', down_time=.12, after_sleep=.8)
    if task.ocr(0,.16,.15,.30, match=re.compile('BACKSPACE')):
        task.send_key('backspace', down_time=.12, after_sleep=1)
        if task.ocr(.25,.25,.8,.8, match=re.compile('退出|离开')):
            task._activity_click((.25,.4,.8,.85), ['确认', '确定'])
    return bool(task.wait_ocr(.60,.06,.88,.13, match=re.compile('奇想日历'), time_out=30))
