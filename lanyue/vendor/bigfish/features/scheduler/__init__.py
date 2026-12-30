# -*- coding: utf-8 -*-
"""进程内调度模块。

随主界面进程启动，不监听端口、不拉子进程；配置与运行记录落在 DATA_DIR/scheduler_data。
账号 Cookie 仍由账号库持有，调度只按账号名读取。
"""

__version__ = "1.0.0"
