"""用户可见的任务说明与常用设置。配置键保持不变。"""
SETTINGS = {
 'Manage Eurekas': {
  'Inspect Only':'开启时只记录缺色，不强化、不锁定、不分解。',
  'Collect Rainbow':'关闭时只收集四个普通色。开启后只缺彩色也继续普通强化，受本次上限限制。两种模式都不使用臻彩材料。',
  'Upgrade Limit':'0 表示不限次数。填正整数可限制本次强化件数。金币或材料不足以升到 10 级时停止。',
  'Auto Dismantle':'开启后每批最多分解 5 件未锁定的五星 10 级普通色闪光，保留彩色。从分解页启动时只分解。',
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
  'Run Fearless Heart Trial':'关闭后只跳过试炼，剩余体力按下方设置处理。',
  'Wish Eureka Stage':'只在朝夕心愿需要时挑战一次。默认从最下方往上找能快速挑战的关卡。',
  'Wish Eureka Stage Name':'填写游戏里的关卡名。不能快速挑战就跳过。',
  'Wish Eureka Stage Index':'1 是最下方的关卡。指定关卡不可用时跳过。',
  'Remaining Energy Use':'完成心愿所需的挑战后，再按这里的选择使用剩余体力。',
  'Energy Eureka Stage':'每次消耗40体力，不足40就停止。默认从最下方往上找能快速挑战的关卡。',
  'Energy Eureka Stage Name':'填写游戏里的关卡名。不能快速挑战就跳过。',
  'Energy Eureka Stage Index':'1 是最下方的关卡。指定关卡不可用时跳过。',
  'Use Daily Completion Items':'允许使用已有的每日任务完成道具。',
  'Allow Lookbook Likes':'需要时给一条作品点赞。关闭后，部分日期的星海拾光可能无法达到 500 分。',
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
