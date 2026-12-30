# 造梦西游5助手 · 懒月工作台

**Lanyue Workbench v1.1** | Windows 与 Android 独立版本。  
个人维护的非官方游戏辅助工作台，与游戏运营方无隶属关系。

## 主要功能

- 自定义一键日常方案，按优先级执行，保留账号和存档之间的方案设置。
- 主线、常用副本、首次通关、精英和绝煞；支持关卡与次数设置。
- 限时活动按已核验的配置和共享免费次数显示、执行，保留逐轮结果核对。
- 背包、仓库、材料/消耗品批量处理及角色养成等工具。
- 游戏版本和活动配置适配；未知玩法须经验证后启用。
- Android 独立运行的竖屏界面，不依赖 Windows 主机。

## 源码结构

| 目录 | 内容 |
| --- | --- |
| lanyue/ | Python 本机服务、任务目录、Web 界面、内置参考模块 |
| engine/core/ | 内部执行器、已核验的游戏配置快照与查询 |
| desktop/ | Windows WebView2 外壳、构建脚本、图标及必要组件 |
| android/ | 独立 Android app 源码、移动界面覆盖层与构建资产（11008） |
| tests/ | 离线测试、虚拟回包数据 |

## 开发运行

- Python 3.12；在隔离环境安装 requests、pycryptodome，运行 python run.py 打开本机浏览器模式。
- Windows 图形外壳需 WebView2 Runtime、.NET Framework x64 C# 编译器。运行 desktop/build.ps1 重建外壳。便携启动脚本需要本机 runtime/python/ 目录（本源码仓库未提交运行时与构建缓存）。
- Android 使用 JDK 17、Gradle 8.9、Android SDK 35，配置 LANYUE_BUILD_PYTHON 指向本机 Python 3.12。参见 android/README.md。
- 离线测试：python -m unittest discover -s tests -p "test_*.py"；测试所需配置与运行环境以具体测试说明为准。不要使用真实账号或真实存档运行开发测试。

## 隐私与使用边界

本仓库为干净的源码备份。真实账号、Cookie、密码、已有方案、存档、日志、缓存、运行报告及 APK 签名密钥**均未上传**。运行中产生的本地数据一律保留在本机。未提交的 Windows 运行时和 Android 签名材料需自行在获授权的开发环境配置。

部分游戏功能取决于服务器回包、活动开放状态及实际免费额度，不能保证未来未知活动立即可用。真实操作可能消耗游戏资源，提交前应自行核对并遵守游戏规则。所有开发验证均使用离线虚拟数据。第三方组件及游戏配置的权利归各自权利人，本仓库不声明对它们的所有权，也不授予额外分发许可。

## 软件版本更新（Windows / Android）

- 在客户端打开「游戏与配置 → 软件更新」，检查正式发行版。若有新版本，点击「立即更新」，核验 SHA-256 后安装；已有方案、账号、存档及游戏配置仍留在本机。
- Android 必须以同包名、同签名覆盖安装，不要先卸载。首次需系统授权安装应用并确认更新。Windows 必须退出当前任务，由独立更新进程原位替换软件文件，异常时回滚。
- 官方游戏配表的独立自动适配与软件升级相互独立。软件更新只读取本项目 GitHub Releases，不从参考工具箱直接运行新代码。
- 发布 tag 格式 `v1.1-build11008`（保持递增数字）；正式发行版必须上传 `Lanyue-Windows-update.zip` 和 `Lanyue-Android.apk` 两个命名固定的资产，GitHub 提供 SHA-256。先验证两端安装，再公开 release。下一次提升 `lanyue/software_update.py`、Android versionCode 和资产标记的 build 编号；同步 Android bundle-files.txt 并重建签名 APK。
- Windows 更新包由 `python desktop/pack_update.py Lanyue-Windows-update.zip` 生成；需先构建 Windows 外壳。便携全量包可作为初次安装使用，软件更新包不包含 Python 运行时。11007 及更早版本需要首次手动升级至 11008，之后可内置检查更新。
### 11008 更新内容

- 引入独立软件更新检查，校验发行包、Windows 退出后原位替换与回滚，Android 同签名覆盖安装。
- 参考工具箱更新思路：https://github.com/Li-YongChao-sdu/zm5-toolbox （2026-12-22、12-27、12-29）。新增官方主线连续关卡识别、蛮荒解锁状态区分、连接快速失败和心跳限频、明确未扣资源时才跳过出售拒绝。
- 已有活动动态配置与过期隐藏保留，节日登录门槛、时间窗口、奖励表继续校验；配置缺失时不发游戏写请求。未知玩法仍需验证，不猜测协议。