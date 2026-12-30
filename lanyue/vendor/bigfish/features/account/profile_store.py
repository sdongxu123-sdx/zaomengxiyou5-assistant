# -*- coding: utf-8 -*-
"""配置方案本地存取：账号 + 存档槽 + 全部勾选项。

存储格式选用 JSON（UTF-8），与项目既有 account.local.json / union_roster.json 保持一致：
纯文本、可读可手改、便于备份与分享，且只用标准库 json，不引入额外依赖。

文件结构::

    {
      "version": 1,
      "profiles": {
        "日常-主号": {
          "name": "日常-主号",
          "account": "xxx",
          "slot": 3,
          "saved_at": "2026-10-16 20:31:00",
          "settings": { ...与 gui_config 同构的配置字典... }
        }
      }
    }
"""
import json
import os
import re
from datetime import datetime

from runtime_paths import config_path

PROFILE_FILE = config_path("profiles.local.json")
FORMAT_VERSION = 1
MAX_NAME_LENGTH = 40
_INVALID_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class ProfileStore:
    """profiles.local.json 的读写入口。"""

    def __init__(self, path=PROFILE_FILE):
        self.path = path

    # ---------- 读写 ----------

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as stream:
                data = json.load(stream)
        except (OSError, ValueError):
            return {}
        profiles = data.get("profiles") if isinstance(data, dict) else None
        return profiles if isinstance(profiles, dict) else {}

    def _write(self, profiles):
        payload = {"version": FORMAT_VERSION, "profiles": profiles}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    # ---------- 名称校验 ----------

    @staticmethod
    def check_name(name):
        """校验并按需规范化方案名称，非法时抛 ValueError。"""
        name = str(name if name is not None else "").strip()
        if not name:
            raise ValueError("请填写配置方案名称")
        if len(name) > MAX_NAME_LENGTH:
            raise ValueError("配置方案名称不能超过 %d 个字符" % MAX_NAME_LENGTH)
        if _INVALID_NAME.search(name):
            raise ValueError('配置方案名称不能包含 \\ / : * ? " < > | 等字符')
        return name

    # ---------- 对外接口 ----------

    def summaries(self):
        """全部方案的概要（不含 settings），按保存时间倒序。"""
        rows = []
        for name, item in self._load().items():
            if not isinstance(item, dict):
                continue
            
            settings = item.get("settings") or {}
            # print("DEBUG summaries:", name, item.get("slot_p1"), item.get("slot_p2"))
            rows.append({"name": name, 
                         "account": str(item.get("account") or ""),
                         "slot": int(item.get("slot") or 0),
                         "saved_at": str(item.get("saved_at") or ""),
                         "slot_p1": str(item.get("settings").get("slot_p1") or ""),
                         "slot_p2": str(item.get("settings").get("slot_p2") or "")})
        rows.sort(key=lambda row: row["saved_at"], reverse=True)
        return rows

    def get(self, name):
        """取回完整方案（含 settings），不存在返回 None。"""
        item = self._load().get(str(name))
        return dict(item) if isinstance(item, dict) else None

    def save(self, name, settings, account="", slot=0):
        """新增或覆盖方案，返回概要。"""
        name = self.check_name(name)
        if not isinstance(settings, dict):
            raise ValueError("配置内容无效")
        profiles = self._load()
        profiles[name] = {
            "name": name,
            "account": str(account or ""),
            "slot": int(slot or 0),
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "settings": settings,
        }
        self._write(profiles)
        return {key: profiles[name][key]
                for key in ("name", "account", "slot", "saved_at")}

    def delete(self, name):
        """删除方案，存在并删除成功返回 True。"""
        profiles = self._load()
        if str(name) not in profiles:
            return False
        del profiles[str(name)]
        self._write(profiles)
        return True
