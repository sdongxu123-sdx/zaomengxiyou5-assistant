# Android 独立版（v1.4 / 11031）

使用同一套本地 Python 业务引擎与移动端覆盖层。项目包含最新已验签版本使用的干净 app/src/main/assets/workbench.zip，但不含个人数据和签名材料。

1. 安装 JDK 17、Gradle 8.9、Android SDK 35（build-tools 35）。设置 JAVA_HOME、ANDROID_HOME 和 LANYUE_BUILD_PYTHON（Python 3.12）。
2. 每次更新共用源码，先运行 python android/pack_bundle.py（在仓库根目录运行）。该脚本严格使用 bundle-files.txt 白名单，移动端专用源文件从 android/overlay/ 读取。
3. 进入 android，运行 gradle :app:assembleRelease，如需正式安装包使用自己的签名材料签名；不要将密钥或密码提交到 Git。
4. 使用虚拟测试账号/存档验证；不要把真实账号、状态或日志写入仓库。

versionName=1.4，versionCode=11031。修改资产后增加 versionCode，并同步 MainActivity.java 中的资产升级标记。

Android 独立版本：每次安卓更新仅增加安卓版本号 0.1，versionCode 使用递增的构建号；Windows 版本不跟随。android/pack_bundle.py 自动生成 Android 专有的版本显示和 android-release-feed.json 更新地址。
