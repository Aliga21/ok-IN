"""听世界发问。题目随机抽取，按题义和选项文字匹配，不依赖第几题或选项顺序。"""
import math
import re
import unicodedata

import cv2
import numpy as np

from src.tasks.GameFrame import resize_bgr


# 关键词只用于区分题型。每个答案必须能唯一对应到本次题面上的选项。
RULES = (
    ('心愿原野以下哪些|关于心愿原野', ('心王国', '愿望神')),
    ('女王行宫', ('微风绿野|微风原野', '只.*遗迹')),
    ('单品灵.*列车|列车.*力量', ('奇想力',)),
    ('花愿镇.*广场|花愿镇.*中心', ('许愿树',)),
    ('祈愿树林.*传奇', ('光狐',)),
    ('跳得比树|比树.*高', ('树.*不会跳',)),
    ('赛跑.*超过了第二名|超过了第二名.*第几名', ('^第二名$',)),
    ('魂隙|魂隙指的|魂隙指|说的魂', ('灵魂.*肉身',)),
    ('帕克.*职责|索尔人.*职责', ('引渡', '维持轮回')),
    ('菇.*生态|生态.*菇|菇.*角色', ('分解者',)),
    ('小蜗.*食物|小蜗.*吃|蜗牛.*果', ('蜗蜗果',)),
    ('菇.*时间', ('孢子',)),
    ('伊刻罗斯|掌管什么的神明', ('^轮回$',)),
    ('说出它的名字.*消失|名字它就消失', ('^安静$',)),
    ('磐城.*能源|机械.*能源|机械.*能量', ('龙之心',)),
    ('城最早.*种族|城.*种族建', ('^巨人$',)),
    ('巨兽堡垒.*下层', ('饲养巨兽', '训练巨兽')),
    ('巨人灭绝|城依靠.*运转', ('^机械$', '自动.*偶')),
    ('齿轮仔.*工作|齿轮仔.*能做', ('建筑|建造', '维修|修理', '烹饪')),
    ('至少有一?个是谎言?者', ('^A是真言者B是谎言者$',)),
    ('硬币.*概率', ('^50%?$',)),
    ('生锈.*灵|噗灵.*露天', ('捡走|捡起',)),
    ('主攻摄影|摄影.*新兴艺术', ('密.*瓦分院',)),
    ('专线.*烟|列车.*烟', ('没有烟|不冒烟|不会冒烟',)),
    ('关于托特波利|托特波利分院以下', ('古典文学', '智慧.*创造')),
    ('艺术学院后.*分院|暖暖.*分院的学生', ('帕拉.*分院',)),
    ('神代语言|西西亚.*名字', ('理想之城',)),
    ('帽蛙.*说话|帽蛙.*发出', ('^呱+$',)),
    ('艺术学院有.*分院|艺术学院.*包括.*分院', ('帕拉.*分院', '奥.*欧分院', '托特.*分院', '密.*瓦分院')),
    ('西西亚.*公共交通', ('^帕.*专线$',)),
    ('裙.*涨价.*降价|裙.*先涨.*又降', ('便宜|低于.*原价|原来.*低',)),
    ('古代.*帕洛|把帕洛石?叫', ('神明.*[泪淚]',)),
    ('植物.*技艺|植物.*技术|植物.*发展', ('炼金',)),
    ('炼金学会.*宗旨', ('守护', '援助民众')),
    ('偷裙子|裙子嫌疑人', ('^甲$',)),
    ('露珀.*分为|露珀.*几类', ('^砂露珀$', '^芽露珀$', '^叶露珀$')),
    ('帕洛石.*心声|心声.*传递', ('瑟.*尔|希莉',)),
    ('露珀.*人类.*关系', ('互相帮助|相互帮助',)),
    ('大面积.*印花|印花.*视觉', ('醒目', '冲击')),
    ('对称构图|对称.*感受', ('稳定.*庄重',)),
    ('之土.*会长', ('希尔西|西塞提|西赛提',)),
    ('成为.*协会.*成员|加入搭配师协会', ('登记',)),
    ('配饰.*作用|配饰.*可以', ('风格', '重点')),
    ('视觉重点.*几个|视觉重点放', ('^一?到两个$|^1到2个$',)),
    ('美鸭梨.*查|通过美鸭梨', ('等级', '任务', '成就')),
)


def compact(text):
    return re.sub(r'[^\u4e00-\u9fff0-9a-zA-Z%]', '', unicodedata.normalize('NFKC', text))


def answers(question, choices):
    question = compact(question)
    options = [compact(s) for s in choices]
    if not question or len(options) not in (3, 4):
        return ()
    matches = [patterns for clue, patterns in RULES if re.search(clue, question)]
    # 算术题根据当前题目计算，不能只记录某次抽到的数字。
    if '画帽鸡' in question and (m := re.search(r'(\d+)只.*?(\d+)只脚.*?画帽鸡', question)):
        count, feet = map(int, m.groups())
        if 2*count <= feet <= 4*count and feet % 2 == 0:
            matches.append((f'^{2*count - feet//2}只$',))
    if '井' in question and (m := re.search(r'(\d+)(?:米|深).*?天.*?(\d+)米?.*?晚.*?(\d+)', question)):
        depth, up, down = map(int, m.groups())
        if 0 < depth <= up:
            matches.append(('^第1天$',))
        elif depth > up > down:
            matches.append((f'^第{1 + math.ceil((depth-up)/(up-down))}天$',))
    if '搭配' in question and (m := re.search(r'(\d+)件上衣(\d+)条下装(\d+)顶帽', question)):
        matches.append((f'^{math.prod(map(int, m.groups()))}套$',))
    if len(matches) != 1:
        return ()
    indices = []
    for pattern in matches[0]:
        hits = [i for i, text in enumerate(options) if re.search(pattern, text)]
        if len(hits) != 1 or hits[0] in indices:
            return ()
        indices.append(hits[0])
    return tuple(sorted(indices))


def choice_locations(frame):
    image = resize_bgr(frame)
    gold = cv2.inRange(image, (75, 112, 181), (174, 204, 251))
    options = []
    for column, (left, right) in enumerate(((131, 174), (471, 509))):
        cap = cv2.morphologyEx(gold[170:370, left:right], cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
        for x, y, w, h, area in cv2.connectedComponentsWithStats(cap)[2][1:]:
            if 23 <= w <= 36 and 21 <= h <= 35 and area > 450:
                options.append((column, round(170 + y + h/2)))
    options.sort(key=lambda p: p[1])
    if len(options) not in (3, 4):
        return []
    top = options[0][1]
    options.sort(key=lambda p: (p[1] - top > 15, p[0]))
    if any(col != i % 2 or abs(y - top - (i//2)*38) > 3 for i, (col, y) in enumerate(options)):
        return []
    return options


def _chosen(frame, options):
    image = resize_bgr(frame)
    active = []
    for i, (col, y) in enumerate(options):
        x = 364 + col*336
        region = image[y-9:y+9, x:x+44]
        if (cv2.inRange(region, (75, 178, 233), (181, 246, 255)) > 0).mean() > .52:
            active.append(i)
    return tuple(active)


def read_question(task, options, height=1080):
    def read(x, y, right, bottom):
        boxes = task.ocr(x/905, y/509, right/905, bottom/509, target_height=height)
        return ''.join(box.name for box in sorted(boxes, key=lambda box: (box.y, box.x)))

    stem = read(128 if height == 1080 else 110, 143, 787, options[0][1]-14)
    choices = [read(173+col*336, y-16, 429+col*336, y+16) for col, y in options]
    return stem, choices


def _progress(task, number):
    return task.ocr(.72, .145, .81, .23, match=re.compile(fr'{number}\s*[/／]\s*5'))


def _press(task, x, y):
    task.move_relative(x, y)
    task.sleep(.11)
    task.click_relative(x, y, after_sleep=.38)


def answer_quiz(task):
    for question_number in range(1, 6):
        if not task.wait_until(lambda: _progress(task, question_number), time_out=4):
            return False
        task.sleep(.32)
        options = choice_locations(task.frame)
        if not options or _chosen(task.frame, options):
            return False
        for resolution in (1080, 1536):
            stem, choices = read_question(task, options, resolution)
            select = answers(stem, choices)
            if select:
                break
        else:
            task.log_info(f'还没确认这道题的答案，已停在第 {question_number} 题。')
            return False
        for position, index in enumerate(select):
            column, y = options[index]
            for _ in range(2):
                if _chosen(task.frame, options) != select[:position]:
                    return False
                _press(task, (265+336*column)/905, y/509)
                if _chosen(task.frame, options) == select[:position+1]:
                    break
            else:
                return False
        label = '提交考核' if question_number == 5 else '下一题'
        for _ in range(2):
            text = ''.join(b.name for b in task.ocr(.405, .79, .59, .906))
            if not (label in compact(text) or (question_number < 5 and compact(text) == '下题')):
                return False
            if _chosen(task.frame, options) != select:
                return False
            _press(task, .498, .853)
            task.sleep(.42)
            if question_number == 5 or not _progress(task, question_number):
                break
    return True
