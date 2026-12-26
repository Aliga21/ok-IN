import re

OVERFLOW = ['祝福闪光数量溢出']
DISMANTLE = re.compile(r'^祝福闪光\s*[·・.]?\s*分解$')
FOUR = re.compile(r'^4\s*星及以下素材$')
THREE = re.compile(r'^3\s*星及以下素材$')


def clear_overflow_once(task):
    """只选择用户指定的四星及以下，一次分解；异常交给用户。"""
    if task.ocr(.15,.10,.85,.55, match=OVERFLOW):
        if not task._activity_click((.45,.45,.85,.85), ['确认', '确定'], delay=1):
            return False
    if not task.ocr(0,0,.35,.13, match=DISMANTLE):
        if not task.wait_ocr(.65,0,.98,.15, match=re.compile(r'祝福闪光'), time_out=6):
            return False
        if not task._activity_click((0,.10,1,.98), re.compile(r'^分解$'), delay=1):
            return False
    if not task.wait_ocr(0,0,.35,.13, match=DISMANTLE, time_out=5):
        return False
    # 不沿用用户先前可能手动选中的五星素材。
    if not task.ocr(.77,.42,.86,.49, match=re.compile(r'^0$')):
        task.log_warning(task.tr('分解列表已有素材或预览数量不明，请手动清空后重试。'))
        return False
    if not task.ocr(.64,.68,.83,.74, match=FOUR):
        if not task._activity_click((.64,.68,.83,.74), THREE):
            return False
        if not task._activity_click((.64,.45,.83,.69), FOUR):
            return False
    if not task.wait_ocr(.64,.68,.83,.74, match=FOUR, time_out=3):
        return False
    if not task._activity_click((.82,.68,.96,.75), re.compile(r'^[一键]*键放入$'), delay=.8):
        return False
    if not task.ocr(.64,.68,.83,.74, match=FOUR):
        return False
    if not task.ocr(.77,.42,.86,.49, match=re.compile(r'^[1-9]\d*$')):
        task.log_warning(task.tr('没有可分解的四星及以下素材，请手动分解。'))
        return False
    if not task._activity_click((.82,.88,.99,.97), re.compile(r'^分解$'), delay=1):
        return False
    if not task.wait_ocr(.20,.08,.80,.45, match=['恭喜获得', '分解成功'], time_out=6):
        task.log_warning(task.tr('分解结果未核验，请手动检查；不重复提交。'))
        return False
    task.send_key('f', down_time=.12, after_sleep=1)
    if task.ocr(.20,.08,.80,.45, match=['恭喜获得']):
        task.click_relative(.50,.75, after_sleep=1)
    task.info_set('祝福闪光分解', task.tr('已按4星及以下素材分解一次'))
    return True
