# 造梦西游5助手 · 懒月工作台

**Lanyue Workbench · Windows v1.2 / Android v1.3** · Windows / Android · 本地独立运行

把日常玩法、副本挑战、账号与存档管理、背包整理和养成工具放进一个统一的工作台。已经设好的方案可以反复使用，日常按选择与实际可用次数执行，不必在不同界面之间频繁切换。

这是个人维护的非官方游戏辅助工作台，与游戏运营方无隶属关系。

[Windows v1.2 下载](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases/tag/v1.2-build11016) · [Android v1.3 下载](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases/tag/v1.3-build11017) · [全部版本](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases) · [问题反馈](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/issues)

## 界面预览

### 懒月开场动画

![月牙星轨启动界面](docs/screenshots/startup-windows.png)

### Windows 一键日常

![Windows 任务列表：限时活动、关卡选项与执行次数](docs/screenshots/desktop-daily.png)

### 手机独立运行与软件更新

<table>
<tr>
<td width="42%" align="center"><img src="docs/screenshots/android-daily.png" width="288" alt="Android 一键日常竖屏布局"></td>
<td align="center"><img src="docs/screenshots/software-update.png" width="480" alt="Windows 内置软件更新检查"></td>
</tr>
<tr>
<td align="center">Android · 竖屏卡片与单项任务执行</td>
<td align="center">游戏与配置 · 检查版本并下载更新</td>
</tr>
</table>

以上为实际工作台界面的离线测试截图，使用虚拟账号与模拟版本状态；没有真实游戏账号、存档或交易数据。截图中的任务开放、勾选状态、版本和大小仅用于演示，不代表当前服务器情况。

### 更新公告

<table><tr><td align="center"><img src="docs/screenshots/android-announcements.png" width="280" alt="Android 更新公告"></td><td align="center"><img src="docs/screenshots/desktop-announcements.png" width="480" alt="Windows 更新公告"></td></tr></table>

### 轮回试炼

![轮回试炼专页（模拟账号）](docs/screenshots/rebirth-trial.png)

## 功能介绍

| 模块 | 可以做什么 |
| --- | --- |
| 一键日常 | 自定义多套方案与勾选任务，保留关卡、策略、次数等设置；支持单项执行和整套执行；方案可用分享码复制或跨设备导入。 |
| 日常与周常 | 任务接取和奖励、经验/掉宝等加成、竞技场、斗宠大会、常用日常、周期副本与领奖。 |
| 主线与副本 | 主线刷图、通关路线、首通、精英、绝煞和其他已接入副本；选择关卡、免费额度或自定义执行次数。 |
| 限时活动 | 根据官方配置识别当期已接入玩法、开放窗口及共享免费次数；自动隐藏过期入口，不猜测未知活动的执行协议。 |
| 角色与灵宠养成 | 已接入的幻兽派遣、喂养、灵宠采集、角色成长和相关养成功能。 |
| 背包与仓库 | 库存查询、装备与材料分类、消耗品使用、材料出售等已接入的批量整理工具，区分支持范围及状态核对。 |
| 账号与记录 | 账号、存档、方案管理与运行记录；在本机保存必要设置，方便切换存档并查看任务执行结果。 |
| 版本与更新 | 独立检查官方游戏配置和软件发行版本，在 Windows 和 Android 上使用相应安装方式更新。 |

一键日常的设计原则是优先处理加成、在相关任务前接取任务、在后段处理领奖和低优先级周常。具体任务是否可执行仍取决于当前版本、账号条件、剩余次数和服务器结果。

## 下载安装

前往 [GitHub Releases](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases) 下载与你的设备对应的正式发行资产：

| 平台 | 首次安装 | 后续升级 |
| --- | --- | --- |
| Windows x64 | 下载 `Lanyue-Windows-portable.zip`，完整解压后启动工作台。不要在压缩包里直接运行。 | v1.1 build 11008 起，在「游戏与配置 → 软件更新」检查更新。 |
| Android | 下载 `Lanyue-Android.apk`，按系统提示安装；手机客户端可独立运行，无需连接电脑。 | 同包名、同签名覆盖安装，保留原有本地数据。 |

首次使用进入「账号与存档」管理自己的账号，然后回到「一键日常」建立方案。请仅管理本人或已经授权的账号。

**旧版本升级注意：** build 11007 及更早版本没有新版内置更新机制，需要先通过正式发行包手动升级。软件更新前停止任务，避免更新时中断正在进行的操作。Android 不要先卸载后重装。

> Windows 的 `Lanyue-Windows-update.zip` 是供更新器使用的更新包，并非完整的首次安装包。下载文件应来自本项目正式发行页，不要使用来源不明的安装包。

## 游戏版本适配与安全执行

- 通过官方配置识别活动编号、开放日期、游戏关卡以及部分玩法的免费次数上限；例如节日登录可随当期官方配置变更。
- 已注册的同类活动可以在官方配表更新后适配新一期活动，新主线、精英、绝煞及噩梦关卡按现有验证规则识别。
- 不把全新的玩法或不明协议自动当成可执行任务；条件不满足、配置异常或额度不足时停止或跳过。
- 对有提交后果的任务，尽量核对回包、实际次数、库存与余额；结果不明时不连续重发。
- 官方游戏配表更新与懒月软件更新是两个独立机制。前者更新游戏资料，后者下载本项目的正式发行包。

## 源码结构

| 目录 | 内容 |
| --- | --- |
| `lanyue/` | Python 本机服务、任务目录、Web 界面、产品逻辑及参考模块 |
| `engine/core/` | 内部执行器、已核验的配置适配、查询和任务逻辑 |
| `desktop/` | Windows WebView2 外壳、构建与更新脚本 |
| `android/` | 独立 Android App、移动界面覆盖层与构建资产 |
| `tests/` | 离线回归测试、虚拟回包和测试数据 |
| `docs/screenshots/` | 离线测试界面截图 |

## 开发运行

- Python 3.12：建议在隔离环境安装 `requirements.txt` 中的依赖，通过 `python run.py` 打开本机浏览器方式。
- Windows 图形外壳：需 WebView2 Runtime 与 .NET Framework x64 C# 编译器，运行 `desktop/build.ps1` 重建。便携启动还需要匹配的本机 Python 运行时目录。
- Android：JDK 17、Gradle 8.9、Android SDK 35，配置 `LANYUE_BUILD_PYTHON` 指向 Python 3.12。详见 [Android 构建说明](android/README.md)。
- 离线测试：`python -m unittest discover -s tests -p "test_*.py"`。测试使用虚拟数据与替身执行器，不使用真实账号或存档。

## 隐私与使用边界

本仓库仅公开项目源码及相关构建资料。真实账号、Cookie、密码、个人方案、存档、日志、缓存、运行报告及 APK 签名密钥均未上传。运行中产生的本地业务数据不应被提交到仓库。未提交的运行时与签名材料须在获授权的开发环境自行配置。

游戏服务端规则和活动安排可能改变；辅助执行可能影响游戏资源、进度与账号，请遵守游戏用户协议与相关规定、谨慎使用。本项目不能保证任何模式都适用于未来未知游戏版本，也无法保证账号不受限制。

第三方组件、游戏名称及资料的权利归各自权利人。项目参考了 [造五活动助手（zm5-toolbox）](https://github.com/Li-YongChao-sdu/zm5-toolbox) 的功能组织和动态适配思路，感谢原项目维护者。本仓库不声明对第三方材料的所有权，也不额外授予分发许可。

## 软件版本更新（Windows / Android）

- 客户端侧栏常驻「更新公告」，仅查看本平台历史版本；有新版才显示「新版本更新」。也可从「游戏与配置 → 软件更新」手动检查，核验 SHA-256 后安装。
- Android 必须以同包名、同签名覆盖安装，首次需系统授权并确认；Windows 停止任务后由独立更新进程替换软件文件，异常回滚。已有方案、账号与存档仍留在本机。
- 两端版本独立维护：Windows 使用 windows-release-feed.json，Android 使用 android-release-feed.json；旧版共用更新通道用于首次迁移。公告源位于 lanyue/static/release-announcements.json，支持在线同步与离线查阅。

### 最近两次更新

**2026-12-30 · 轮回30层、动态开场与侧栏优化（Windows v1.2 / Android v1.3 修复版）**

- 核对官方当前客户端与配表：第21层投票决定下期妖王，与继续闯关无关。轮回试炼目标开放至30层，不自动投票。目标按1–30层数值排序，显示官方人阶、地阶、天阶各十重，默认13及原目标保持不变。逐层核对官方关卡、战力、期次及结算回包；需要录像或联机战斗则停止。14至30层通过离线模拟，未使用真实账号在线挑战。
- 更新公告与新版本更新按钮紧凑并排，Windows 和 Android 的历史公告仍完全独立。原有方案及保存目标不变。
- 两端增强原生动态开场，月牙浮现、星光绕行、标题淡入，准备就绪后自然切换，不添加冗长片头。

**2026-12-30 · 开场动画与轮回试炼专页（Windows v1.2 / Android v1.3 修复版）**

- 两端统一懒月月牙星轨开场动画；公告分别展示本平台历史记录。
- 角色养成末项新增轮回试炼专页，动态同步30层和7档奖励，独立显示挑战与领奖窗口；该版本自动挑战上限20层（本次更新已扩展）。

[完整历史发行记录](https://github.com/sdongxu123-sdx/zaomengxiyou5-assistant/releases)
