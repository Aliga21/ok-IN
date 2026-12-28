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
TABLE = re.compile(r'打开素材激化台')
INSTANCE = re.compile(r'BACK\s*SPACE', re.I)
CHOICE = (.58, .11, .83, .215)
EXPECTED = (.65, .20, .90, .38)
REWARD = (.2, .08, .8, .45)
CONTINUE = re.compile(r'空白(?:区域|处).*继续')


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

    def description(self):
        if self.mode == LEGACY:
            return self.mode
        limits = {PIECES: f'≥ {self.pieces} 件', WEIGHT: f'≥ {self.weight} kg'}
        return ' 或 '.join(limits[key] for key in FILTERS[self.mode])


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


def open_table(task, product):
    if not task.ocr(*TITLE, match=['素材激化']):
        if not task.ocr(.35, .20, .75, .55, match=TABLE):
            if not task.ocr(*TITLE, match=['素材激化幻境']):
                if not task._open_calendar():
                    return False
                task.click_relative(.59, .205, after_sleep=1.2)
                if not task.wait_ocr(*TITLE, match=['幻境挑战'], time_out=6):
                    return False
                if not task._find_realm_entry(['素材激化幻境'], area=(.04, .12, .96, .88)):
                    return False
                if not task.wait_ocr(*TITLE, match=['素材激化幻境'], time_out=6):
                    task.log_warning('未进入素材激化幻境详情。')
                    return False
            # “前往”先亮起来，地图过渡动画结束后才能接收点击。
            task.sleep(.9)
            for attempt in range(2):
                if not task._activity_click((.45, .75, .98, .98), re.compile(r'^(前往|进入|挑战|进入幻境)$'), delay=1.6):
                    return False
                if not task.ocr(*TITLE, match=['素材激化幻境']):
                    break
            else:
                task.log_warning('游戏未响应前往，已停止进入幻境。')
                return False
            if not task.wait_ocr(0, .16, .15, .30, match=INSTANCE, time_out=40):
                task.log_warning('未确认已到达素材激化台。')
                return False
            task.sleep(.9)
            if not task.ocr(.35, .20, .75, .55, match=TABLE):
                task.send_key('w', down_time=.82, after_sleep=.7)
        if not task.wait_ocr(.35, .20, .75, .55, match=TABLE, time_out=5):
            return False
        task.send_key('f', down_time=.12, after_sleep=1)
        if not task.wait_ocr(*CHOICE, match=['选择产物'], time_out=6):
            return False
    if task.ocr(*CHOICE, match=['选择产物']):
        if not task._activity_click((.59, .24, .97, .85), [product], timeout=6, delay=.9):
            return False
    return bool(task.wait_ocr(*TITLE, match=['素材激化'], time_out=6))


def escalate_remaining(task):
    settings = {**DEFAULTS, **task.config}
    product = settings[PRODUCT]
    rule = MaterialRule(settings[FILTER], settings[PIECES], settings[WEIGHT])
    if product not in PRODUCTS or not rule.valid():
        task.info_set('素材激化', '兑换设置有误，已跳过')
        return False
    if not open_table(task, product):
        return False
    if not task.wait_ocr(*EXPECTED, match=[product], time_out=5):
        return skip_escalation(task, f'未确认兑换目标为{product}')
    energy = task.wait_ocr(.88,.015,.96,.08, match=re.compile(r'\d+\s*/\s*350'), time_out=5)
    available = int(re.search(r'\d+', energy[0].name)[0]) if energy else 0
    if not 10 <= available <= 350:
        return skip_escalation(task, '剩余体力不足或未确认')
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
        return skip_escalation(task, f'未找到库存{rule.description()}的材料')
    task.log_info(f'用库存为 {chosen[1].name} 的材料兑换{product}。')
    task.click_box(chosen[1], after_sleep=.8)
    if not task.wait_ocr(.3,.25,.7,.45, match=['选择材料'], time_out=4):
        return False
    task.click_relative(1122/1920, 470/1080, after_sleep=.6)  # 已观察到的最右侧最大值按钮。
    costs = task.ocr(.56,.56,.61,.60, match=re.compile(r'^\d+$'))
    cost = int(costs[0].name) if len(costs) == 1 else 0
    if not 0 < cost <= available or cost % 10:
        task.log_warning('激化最大数量的体力开销未核验，未确认。')
        return False
    if not task._activity_click((.50,.63,.65,.71), ['确认'], delay=.8):
        return False
    if not task.ocr(*EXPECTED, match=[product]) or not task.ocr(.80,.78,.86,.83, match=[str(cost)]):
        task.log_warning('未确认最终产物或体力数量，已停止激化。')
        return False
    task.log_info(f'素材激化已核验：{product}，剩余体力{available}，本次消耗{cost}。')
    if not task._activity_click((.70,.82,.91,.92), ['激化材料'], delay=1):
        return False
    return finish_escalation(task, product, cost)


def finish_escalation(task, product, cost):
    # 激化动画实测超过8秒；提交后只等待结算，不能重复消耗。
    if not task.wait_ocr(*REWARD, match=['恭喜获得'], time_out=35):
        task.log_warning('激化已提交但未确认结算，请检查奖励；本次不重复提交。')
        return False
    detail = f'，消耗{cost}体力' if cost is not None else '，奖励已核验'
    task.info_set('素材激化', f'{product}：已激化{detail}')
    # 弹窗背后仍能看到“素材激化”。等继续提示出现，再确认弹窗确实关闭。
    task.sleep(.85)
    for _ in range(3):
        if not task.ocr(*REWARD, match=['恭喜获得']):
            break
        if not task.wait_ocr(.77, .90, .993, .99, match=CONTINUE, time_out=3):
            break
        task.send_key('f', down_time=.12, after_sleep=1)
    if task.ocr(*REWARD, match=['恭喜获得']) or not task.wait_ocr(*TITLE, match=['素材激化'], time_out=5):
        task.log_warning('材料已兑换，未确认返回激化台。本次不重复兑换。')
        return False
    return leave_escalation(task)


def skip_escalation(task, reason):
    task.info_set('素材激化', f'{reason}，已跳过')
    leave_escalation(task)
    return False


def leave_escalation(task):
    for _ in range(2):
        if not task.ocr(*TITLE, match=['素材激化']):
            break
        task.move_relative(.60, .10)
        task.sleep(.6)
        task.send_key('esc', down_time=.12, after_sleep=1.25)
    if task.wait_ocr(0,.16,.15,.30, match=INSTANCE, time_out=5):
        task.send_key('backspace', down_time=.12, after_sleep=1)
        if task.ocr(.25,.25,.8,.8, match=re.compile('退出|离开')):
            task._activity_click((.25,.4,.8,.85), ['确认', '确定'])
    return bool(task.wait_ocr(.60,.06,.88,.13, match=re.compile('奇想日历'), time_out=35)
                and not task.ocr(0,.16,.15,.30, match=INSTANCE))
