# ok-IN · Infinity Nikki assistant

[Windows installer](https://github.com/Aliga21/ok-IN/releases/latest) · [中文说明](README.md) · [Report an issue](https://github.com/Aliga21/ok-IN/issues)

ok-IN runs daily tasks for the Windows version of Infinity Nikki. The home screen shows progress, pause, resume and stop controls. The interface and game prompts are designed for Simplified Chinese.

1. Download the file ending in `windows-x64-setup.exe`. It includes Python and the required packages.
2. Install on 64-bit Windows 10 or 11. Open ok-IN and click **启动游戏** once. The assistant starts the game through the official launcher. If detection fails, use **连接设置** to locate the official `launcher.exe`. An open game connects automatically.
3. Sign in and use a 16∶9 resolution of at least 1280 × 720. ok-IN requests administrator access to interact with the game. Check **日常设置** before starting. Daily tasks can spend energy and materials. Select **只查看进度** to check progress only.
4. Click **开始日常** and keep the game in the foreground. **暂停** pauses the routine, **继续** resumes it and **停止** ends it. Automatic login, dialogue skipping and fishing have separate switches.

To change the app icon, go to **设置 → 应用图标 → 选择图片**. Preview and apply a local picture or choose **恢复默认** to restore the original icon. The app keeps its own copy and updates the desktop shortcut, taskbar and system tray.

For the Chinese server, choose **工具 → 同步奇想手账** and sign in on the official journal page. You can view banner records, outfit progress, daily tasks and exploration without opening the game. **清除并退出** clears the in-app session and results. The pull calculator uses manually entered balances.

The app checks for stable releases on startup when idle. A notification and a dot next to **设置** indicate an available update. Use **关于 → 检查更新** to check manually.

From v0.1.5 onward, click **更新** in the installed app to download, verify, install and restart automatically. Stop active tasks first. Older versions need one manual installation after exiting the app from the tray. Source users can opt into a separate desktop installation without overwriting the checkout or copying their settings. See the [source setup instructions](README.md#从源码运行) for Python 3.12 and build commands.

This unofficial community tool is based on [ok-script](https://github.com/ok-oldking/ok-script). Review the game rules and account risks before using automation.
