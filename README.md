# 造梦西游5助手 · 懒月工作台

**Lanyue Workbench · Windows v1.3 / Android v1.4** · 双端独立运行

懒月工作台是一款面向《造梦西游5》玩家的综合辅助工具，将日常刷取、关卡挑战、角色养成、背包管理、对战与账号存档整合到统一界面。通过可重复使用的个性化方案，减少重复操作，让游戏进度与资源管理更加直观。

[Windows 下载](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases/tag/v1.3-build11028) · [Android 下载](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases/tag/v1.4-build11029) · [全部版本](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases) · [问题反馈](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/issues)

## 界面预览

![懒月工作台 Windows 主界面](docs/screenshots/desktop-daily.png)

<table>
<tr>
<td width="42%" align="center"><img src="docs/screenshots/android-daily.png" width="280" alt="Android 独立工作台"></td>
<td align="center"><img src="docs/screenshots/software-update.png" width="480" alt="内置软件更新界面"></td>
</tr>
<tr><td align="center">Android · 手机独立运行</td><td align="center">双端版本管理 · 应用内更新</td></tr>
</table>

> 界面截图为离线模拟展示，不包含真实账号或交易数据；实际内容以游戏与当前软件版本为准。

## 主要功能

| 功能模块 | 简介 |
| --- | --- |
| 日常刷取 | 自定义日常方案，集中管理任务、周期玩法、活动与奖励。 |
| 每日必做 | 统一查看与处理常用的每日福利及成长任务。 |
| 关卡与副本 | 提供主线、常用副本及挑战玩法的查询、设置与执行。 |
| 角色与灵宠养成 | 整合角色、装备、法宝、灵宠等养成相关工具。 |
| 背包与资源管理 | 查询、分类整理游戏物品和资源，管理背包与仓库。 |
| 挂机对战 | 支持已接入的对战玩法、个性化执行设置及 BOSS 房间战况展示。 |
| 联盟与社交 | 集中管理联盟相关玩法、联盟资源和邮件等功能。 |
| 账号与方案 | 支持多账号、存档快速切换，以及方案保存、复制和导入。 |
| 游戏适配与版本管理 | 同步已支持的游戏配置与活动信息；双端独立检查更新。 |

## 产品特点

- **统一工作台**：将分散的常用游戏功能集中管理，各模块采用一致的操作方式。
- **个性化方案**：保存多个方案并重复使用，切换账号和存档时保留已有配置。
- **双端体验**：Windows 和 Android 分别适配桌面、竖屏交互，手机无需连接电脑即可运行。
- **动态适配**：根据已核验的游戏配置识别关卡与活动变化；未验证的新玩法不会贸然执行。
- **本地数据与更新**：必要的账号、方案配置保存在设备上，应用支持独立检查软件版本和更新。

## 下载安装

前往 [GitHub Releases](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases) 选择对应平台：

| 平台 | 首次安装 | 后续更新 |
| --- | --- | --- |
| Windows x64 | 下载 `Lanyue-Windows-portable.zip`，完整解压后启动。 | 软件内「游戏与配置 → 软件更新」。 |
| Android | 下载 `Lanyue-Android.apk`，按系统提示安装。 | 软件内检查更新，同包名、同签名覆盖安装。 |

使用前请选择自己的账号与存档，再创建或导入日常方案。更新前结束正在执行的任务；Android 请勿先卸载。Windows 更新专用 ZIP 不用于首次安装。早期未支持应用内更新的版本请通过正式发行包升级。

## 最近两次更新

**Windows v1.3 / Android v1.4** · 2026-12-30

- 优化挂机对战、BOSS 实时战况与输出调节体验；压缩设置留白，改善手机端保存和执行区域与页面切换。

**Windows v1.2 / Android v1.3** · 2026-12-30

- 改进对战设置与日常方案防误触，优化联盟仓库、手机布局与版本管理。

完整更新说明见 [版本发布记录](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases)。

## 开源与使用说明

这是个人维护的非官方游戏辅助项目，与游戏运营方无隶属关系。实际功能受游戏版本、账号条件、剩余次数及服务端结果影响。请仅管理本人或获授权的账号，遵守游戏用户协议，谨慎使用；不保证未来未知版本适配或账号不受限制。

真实账号、密码、个人方案、存档、运行记录及签名密钥均未上传，第三方组件、游戏名称及资料的权利归各自权利人。项目参考了 [造五活动助手（zm5-toolbox）](https://github.com/Li-YongChao-sdu/zm5-toolbox) 的功能组织和动态适配思路，感谢原项目维护者。

<details>
<summary>开发与构建</summary>

- `lanyue/`：本地服务与工作台界面；`engine/core/`：执行与适配逻辑。
- `desktop/`：Windows 外壳及更新工具；`android/`：独立 Android 应用及构建资源。
- `tests/`：离线回归测试；`docs/screenshots/`：界面展示资料。
- Python 3.12：隔离环境安装 `requirements.txt` 后运行 `python run.py`。
- Windows：需要 WebView2 Runtime 与 .NET Framework x64 C# 编译器，可运行 `desktop/build.ps1` 构建外壳。
- Android：详细环境与构建方式见 [Android 构建说明](android/README.md)。
- 测试使用虚拟回包与隔离数据：`python -m unittest discover -s tests -p "test_*.py"`。

</details>
