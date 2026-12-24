"""用户可见的任务说明与常用设置。配置键保持不变。"""
SETTINGS = {
 'Manage Eurekas': {
  'Inspect Only':'开启时只记录缺色。关闭后只强化已有缺色记录的五星零级闪光。',
  'Collect Rainbow':'关闭时只收集四个普通色。开启后只缺彩色也继续普通强化，受本次上限限制。两种模式都不使用臻彩材料。',
  'Upgrade Limit':'本次最多强化几件。新颜色自动锁定，重复普通色直接返回，彩色始终保留并锁定。',
  'Auto Dismantle':'关闭只查看后生效。每批最多分解5件未锁定的五星10级普通色，包括只剩一件的颜色。保留彩色。从分解页启动时只分解。',
 },
 'Auto Fishing': {
  'Bite Wait Timeout': '最多等多少秒让鱼咬钩。',
  'Pull Stage Timeout': '拉鱼超过这个时间就停止本次钓鱼。',
  'Pull No Progress Timeout': '鱼长时间没有拉近时停止，避免一直等待。',
  'Reel Stage Timeout': '收线超过这个时间就停止本次钓鱼。',
 },
 'Auto Login': {},
 'Auto Skip Story': {'Click Cooldown':'两次自动继续之间至少间隔多少秒。'},
 'Daily Inspiration': {
  'Inspect Only':'只查看今天的任务进度，不做任务、不领奖。',
  'Use Daily Completion Items':'允许使用已有的每日任务完成道具。',
  'Allow Lookbook Likes':'需要时给一条作品点赞，帮助完成星海任务。',
  '素材激化产物':'用剩余体力兑换所选奖励。',
  'Material Filter':'按顺序用第一种达标的材料，找不到就跳过。',
  'Minimum Material Count':'库存达到这个件数就能用，兑换后可能低于这个数。',
  'Minimum Material Weight':'库存达到这个重量就能用，兑换后可能低于这个数。',
 },
}

def apply_task_presentation(task):
    visible=SETTINGS.get(task.name)
    if visible is None:
        return
    for key in task.default_config:
        if key.startswith('_'):
            continue
        if key not in visible:
            task.config_type[key] = {**task.config_type.get(key, {}), 'hidden': True}
        else:
            task.config_description[key] = visible[key]
