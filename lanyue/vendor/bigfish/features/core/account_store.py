# -*- coding: utf-8 -*-
"""当前账号文件（account.local.json）读写。

accounts/<账号名>.json 也是同一种结构、同一种落盘格式，
只是路径不同，所以这里只提供 load/save 两个带路径参数的小函数。
"""
import json

from toolbox_core import ACCOUNT_FILE


def load(path=ACCOUNT_FILE):
    with open(path, encoding="utf-8") as stream:
        return json.load(stream)


def save(account, path=ACCOUNT_FILE):
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(account, stream, ensure_ascii=False, indent=2)
