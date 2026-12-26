import re


def claim_weekly_gift(task):
    """只领取已核验的免费每周礼包，不操作价格或购买按钮。"""
    title_area = (0, 0, 0.35, 0.15)
    shop = ["商城", "商店", "Store", "Shop"]
    known = shop + ["奇迹之旅", "Mira Journey", "奇想日历", "Whim Calendar", "每日灵感", "Daily Inspiration"]
    for _ in range(4):
        if task.ocr(*title_area, match=shop):
            break
        if task.ocr(*title_area, match=known):
            task.send_key('esc', down_time=0.12, after_sleep=0.7)
            continue
        if not task.ocr(0.60, 0.06, 0.88, 0.13, match=re.compile('奇想日历|Whim Calendar')):
            task.info_set('每周免费礼包', task.tr('入口未核验'))
            return False
        task.send_key('h', down_time=0.12, after_sleep=1)
        break
    if not task.wait_ocr(*title_area, match=shop, time_out=6):
        task.info_set('每周免费礼包', task.tr('商店未核验'))
        return False
    if not task._activity_click((0, 0.12, 0.20, 0.98), ['甄选礼包'], timeout=5):
        task.info_set('每周免费礼包', task.tr('未找到甄选礼包'))
        return False
    # 必须先进入每周专属详情，不能在商品列表上匹配任意免费按钮。
    weekly = re.compile(r'^(?:每周免费礼包|每周礼包|周免费礼包|Weekly Free Pack|Weekly Pack)$', re.I)
    found = False
    checked = set()
    for _ in range(18):
        boxes = task.ocr(.12,.12,.98,.94)
        for free_box in [b for b in boxes if b.name.strip() == '免费']:
            weekly_labels = [b for b in boxes if re.search(r'本周限购\s*\d+\s*/\s*\d+', b.name)
                             and abs(b.center()[0]-free_box.center()[0]) < task.width*.09
                             and 0 < free_box.y-b.y < task.height*.29]
            if len(weekly_labels) != 1:
                continue
            match = re.search(r'本周限购\s*(\d+)\s*/\s*(\d+)', weekly_labels[0].name)
            if int(match[1]) == 0:
                checked.add((round(free_box.center()[0]/task.width, 2), free_box.name))
                continue
            task.click_box(free_box, after_sleep=.8)
            # 商品详情必须仍明确标价免费，不能点击付费购买或购物车。
            if not task._activity_click((.25,.45,.98,.98), re.compile(r'^免费(?:领取)?$'), delay=1):
                task.info_set('每周免费礼包', task.tr('免费详情未核验'))
                return False
            if task.wait_ocr(.2,.08,.8,.4, match=['恭喜获得'], time_out=5):
                task.click_relative(.5,.75, after_sleep=1)
                task.info_set('每周免费礼包', task.tr('已领取免费礼包'))
                return True
            task.info_set('每周免费礼包', task.tr('领取结果未核验'))
            return False
        if task.ocr(.12,.12,.98,.94, match=weekly):
            found = task._activity_click((.12,.12,.98,.94), weekly)
            break
        if not task.ocr(*title_area, match=shop):
            break
        task.scroll_relative(.80,.55,-5)
        task.sleep(.7)
    if not found:
        if checked:
            task.info_set('每周免费礼包', task.tr('已核验免费周礼包本周限购为0，已领取'))
            return True
        task.info_set('每周免费礼包', task.tr('未找到每周礼包'))
        return False
    if not task.wait_ocr(0.2, 0.1, 0.95, 0.75, match=weekly, time_out=4):
        task.info_set('每周免费礼包', task.tr('详情未核验'))
        return False
    if task.ocr(0.2, 0.3, 0.98, 0.98, match=['已领取', '本周已领取', 'Claimed']):
        task.info_set('每周免费礼包', task.tr('本周已领取'))
        return True
    free = task.ocr(0.25, 0.45, 0.98, 0.98, match=re.compile(r'^(免费|免费领取|Free|Claim Free)$', re.I))
    if len(free) != 1:
        task.info_set('每周免费礼包', task.tr('未确认唯一免费按钮'))
        return False
    task.click_box(free[0], after_sleep=1)
    if task.wait_ocr(0.2, 0.08, 0.8, 0.4, match=['恭喜获得', 'Rewards Obtained', 'Rewards Received'], time_out=5):
        task._dismiss_continue()
        task.info_set('每周免费礼包', task.tr('已领取'))
        return True
    task.info_set('每周免费礼包', task.tr('点击后结果未核验'))
    return False
