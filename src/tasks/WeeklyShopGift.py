"""商城只处理已确认的三份每周免费礼包。"""
import re

from src.tasks.GameKeys import world_menu_available


TITLE = (0, 0, .35, .15)
SHOP = ['商城', '商店', 'Store', 'Shop']
KNOWN = ['奇迹之旅', 'Mira Journey', '奇想日历', 'Whim Calendar', '每日灵感', 'Daily Inspiration']
PACKS = ('虹迹赠礼', '芳馨赠礼', '星实置业之礼')
DETAIL = re.compile(r'^商品详情$')
DETAIL_AREA = (.38, .18, .62, .265)
WEEK = re.compile(r'本周限购([01])[/／]1?$')
REWARD = re.compile(r'恭喜[获狀]得|Rewards Obtained|Rewards Received', re.I)
INFO = '每周免费礼包'


def _list_open(task):
    return task.ocr(*TITLE, match=SHOP) and not task.ocr(*DETAIL_AREA, match=DETAIL)


def _shop(task):
    for _ in range(4):
        titles = {box.name for box in task.ocr(*TITLE)}
        if titles.intersection(SHOP):
            break
        if titles.intersection(KNOWN):
            task.send_key('esc', down_time=.12, after_sleep=.8)
            continue
        if not world_menu_available(task):
            return False
        task.send_key('h', down_time=.12, after_sleep=1.2)
        break
    if not task.wait_ocr(*TITLE, match=SHOP, time_out=6):
        return False
    for _ in range(4):
        if not _list_open(task):
            return False
        if task._activity_click((0, .115, .125, .98), ['甄选礼包'], timeout=1.3, delay=1):
            return True
        task.scroll_relative(.055, .67, -8)
        task.sleep(.75)
    return False


def cards(boxes, width, height):
    """限购标签、名称、免费标价都必须在同一张卡里，不能串到旁边的商品。"""
    for name in (b for b in boxes if b.name.strip() in PACKS):
        x, y = name.center()
        weekly, free, sold = [], [], False
        for other in boxes:
            xx, yy = other.center()
            if abs(xx-x) >= width*.068:
                continue
            label = re.sub(r'\s', '', other.name)
            if .147*height < y-yy < .215*height and (m := WEEK.fullmatch(label)):
                weekly.append(int(m[1]))
            if .024*height < yy-y < .071*height and label == '免费':
                free.append(other)
            if label == '已售罄' and 0 < y-yy < .15*height:
                sold = True
        if sold or weekly == [0]:
            yield name.name.strip(), None
        elif weekly == [1] and len(free) == 1:
            yield name.name.strip(), free[0]


def _zero_total(task, name):
    """详情内只认独立的免费价格、合计0和唯一确认按钮；空白或有额外数字都不确认。"""
    if name not in PACKS or not task.ocr(*DETAIL_AREA, match=DETAIL):
        return None
    if not task.ocr(.265, .508, .414, .594, match=re.compile(f'^{name}$')):
        return None
    price = task.ocr(.26, .577, .416, .65)
    total = task.ocr(.395, .634, .584, .702)
    if [b.name.strip() for b in price] != ['免费'] or [b.name.replace(' ', '') for b in total] != ['合计0']:
        return None
    weekly = task.ocr(.266, .261, .433, .35, match=re.compile('本周限购'))
    if len(weekly) != 1 or not re.fullmatch(r'本周限购\s*1\s*[/／]\s*1', weekly[0].name.strip()):
        return None
    confirm = task.ocr(.385, .695, .608, .783, match=re.compile('^确认$'))
    return confirm[0] if len(confirm) == 1 else None


def _claim(task, pack, button):
    task.click_box(button, after_sleep=.88)
    confirm = task.wait_until(lambda: _zero_total(task, pack), time_out=3)
    if not confirm or not task.hwnd.is_foreground():
        task.info_set(INFO, f'{pack}未确认免费，已停止')
        return False
    task.click_box(confirm, after_sleep=.9)
    if not task.wait_ocr(.20, .08, .82, .4, match=REWARD, time_out=6):
        task.info_set(INFO, f'{pack}领取结果未确认')
        return False
    task.sleep(.78)
    for attempt in range(4):
        reward = task.ocr(.2, .08, .82, .4, match=REWARD)
        if not reward and _list_open(task):
            return True
        if attempt == 3:
            break
        if reward and task.ocr(.65, .85, 1, 1, match=re.compile('空白区域|继续')):
            task.send_key('f', down_time=.12, after_sleep=1.3)
        else:
            task.sleep(.7 if reward else .6)
    task.info_set(INFO, f'{pack}已领取，未确认返回')
    return False


def claim_weekly_gift(task):
    if not _shop(task):
        task.info_set(INFO, '未确认商城礼包入口')
        return False
    done, claimed = set(), set()
    for _ in range(15):
        if len(done) == len(PACKS):
            break
        if not _list_open(task):
            task.info_set(INFO, '未能返回礼包列表')
            return False
        boxes = task.ocr(.11, .123, .98, .949)
        for name, button in cards(boxes, task.width, task.height):
            if name in done:
                continue
            if button is None:
                done.add(name)
                continue
            if not _claim(task, name, button):
                return False
            claimed.add(name)
            done.add(name)
            task.info_set(INFO, f'已领取 {name}')
            break  # 领取会改变排序，必须重新读取页面。
        else:
            if len(done) == len(PACKS):
                break
            task.scroll_relative(.79, .56, -11)
            task.sleep(.81)
    success = len(done) == len(PACKS)
    if success:
        task.info_set(INFO, '本周已领完 3/3' if not claimed else f'本次领取 {len(claimed)} 份，本周已领完')
    else:
        task.info_set(INFO, f'已确认 {len(done)}/{len(PACKS)} 份')
    if _list_open(task):
        task.send_key('esc', down_time=.12, after_sleep=1)
    return success
