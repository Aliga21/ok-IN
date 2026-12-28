"""从美鸭梨打开邮箱，仅领取邮件附件。"""
import re

import cv2

TITLE = (0, 0, .23, .12)
MAIL = re.compile(r'^(?:邮件|邮箱|Mail(?:box)?)(?:\s*\d+\s*[/／]\s*\d+)?$', re.I)
MENU = ['美鸭梨', 'Pear-Pal']
CLAIM_ALL = re.compile(r'^(领取全部|全部领取|Claim All|Collect All)$', re.I)
BUTTON = (.214, .89, .36, .99)
REWARD = ['恭喜获得', 'Rewards Obtained', 'Rewards Received']


def active(frame):
    h, w = frame.shape[:2]
    button = frame[int(h*.925):int(h*.97), int(w*.23):int(w*.34)]
    gold = cv2.inRange(cv2.cvtColor(button, cv2.COLOR_BGR2HSV), (8, 80, 180), (35, 255, 255))
    return (gold > 0).mean() > .20


def claim_mail(task):
    task.info_set('当前步骤', '领取邮件')
    if not task.ocr(*TITLE, match=MAIL):
        if not task.ocr(*TITLE, match=MENU):
            task.info_set('邮件', '未找到美鸭梨菜单')
            return False
        task.sleep(.45)
        task.click_relative(.432, .928, after_sleep=1.2)
        if not task.wait_ocr(*TITLE, match=MAIL, time_out=4):
            task.info_set('邮件', '未能打开邮箱')
            return False
    # 删除已读在同一行左侧，只接受右边完整的领取全部按钮。
    buttons = task.ocr(*BUTTON, match=CLAIM_ALL)
    if len(buttons) == 1 and active(task.frame):
        if not task._activity_click(BUTTON, CLAIM_ALL, delay=1):
            task.info_set('邮件', '未确认领取按钮')
        elif task.wait_ocr(.24, .08, .76, .42, match=REWARD, time_out=5):
            task.info_set('邮件', '已领取邮件附件')
            task._dismiss_continue()
        else:
            task.info_set('邮件', '未确认领取结果，不重复领取')
    elif len(buttons) == 1:
        task.info_set('邮件', '没有可领取的附件')
    else:
        task.info_set('邮件', '未找到领取全部按钮')
    if not task.ocr(*TITLE, match=MAIL):
        return False
    task.send_key('esc', down_time=.08, after_sleep=.9)
    return bool(task.wait_ocr(*TITLE, match=MENU, time_out=4))
