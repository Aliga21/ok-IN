<div align="center">
  <img src="icons/icon.png" width="92" alt="暖暖头像">
  <h1>ok-IN · 无限暖暖助手</h1>
  <p>一键处理日常，在首页查看进度、暂停或停止任务。</p>
  <p><a href="https://github.com/Aliga21/ok-IN/releases/latest"><b>下载 Windows 安装包</b></a>　·　<a href="https://github.com/Aliga21/ok-IN/issues">反馈问题</a>　·　<a href="README_en.md">English</a></p>
</div>

![ok-IN 首页，游戏连接状态为模拟示例](docs/images/home.png)

## 第一次使用

1. 在[发布页](https://github.com/Aliga21/ok-IN/releases/latest)下载文件名以 `windows-x64-setup.exe` 结尾的安装包。已包含运行环境，无需另装 Python。
2. 在 64 位 Windows 10 或 11 上安装，建议使用默认安装位置。打开《无限暖暖》电脑版，登录账号并进入游戏。
3. 使用简体中文游戏界面，画面比例选 16∶9，分辨率至少 1280 × 720。如果修改过游戏按键，先到「设置 → 无限暖暖快捷键」核对。
4. 打开 ok-IN。程序会请求管理员权限，用于操作游戏窗口。右上角显示「游戏已连接」后，点「日常设置」确认本次要做的事，再回首页点「开始日常」。

运行时请把游戏留在前台。需要自己操作时，先点「暂停」，之后可以继续。点「停止」会结束本次日常，独立的自动功能可用右侧开关关闭。

## 常用功能

| 入口 | 能做什么 |
| --- | --- |
| 一键日常 | 检查朝夕心愿、星海拾光、月卡、挖掘、奇迹之旅和每周免费礼包，显示各项检查结果。 |
| 日常设置 | 可以只查看进度。正常执行时可能消耗体力和材料，开始前请检查素材激化、完成道具和点赞选项。 |
| 自动功能 | 分别开关自动登录、跳过剧情和自动钓鱼。钓鱼时先手动抛竿。单独使用自动功能时，到「设置 → 游戏连接设置」点「开始」。 |
| 奇迹之冠 | 检查搭配关卡、补星并领取可领奖励。 |
| 祝福闪光 | 检查缺色，按设置强化、锁定或分解。默认只查看，分解前请先锁好想保留的闪光。 |
| 弹琴 | 在演奏界面使用你自己的乐谱。程序不附带曲库。 |

## 连接与更新

- **找不到游戏**　点首页右上角的「连接设置」，确认选中游戏窗口后刷新。游戏最小化时请先恢复窗口。
- **进度停住**　先暂停并查看提示。遇到游戏更新或未识别的弹窗，请手动处理后再试。
- **安装新版**　从「关于 → 下载新版」前往发布页。先从系统托盘退出旧版，再安装到原目录。更新前建议备份 `configs`，其中包括个人设置和乐谱。
- **反馈问题**　请附版本号、游戏分辨率、出错步骤和已遮住 UID 的截图。不要公开账号、个人配置或完整日志。

## 从源码运行

使用 Windows x64 和 Python 3.12，在英文路径下打开 PowerShell。

```powershell
git clone https://github.com/Aliga21/ok-IN.git
Set-Location ok-IN
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

运行 `./run_tests.ps1` 检查任务逻辑。需要实机素材的回放测试在缺少素材时会跳过。打包使用 Inno Setup 6，运行 `./packaging/build.ps1 -Version 0.1.0` 可在 `dist` 中生成安装包。在 GitHub Actions 手动运行「Windows 安装包」可试打包。推送形如 `v0.1.0` 的版本标签后，流程会在全新 Windows 环境中安装并检查界面，通过后发布安装包和校验文件。

本项目为玩家制作的非官方工具，基于 [ok-script](https://github.com/ok-oldking/ok-script)。游戏名称和图片归相应权利人所有。使用前请了解游戏规则，确认可接受自动操作可能带来的账号风险。
