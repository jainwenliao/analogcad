# -*- coding: utf-8 -*-
"""应用设置持久化：~/.Analog_CAD/setting.json。"""

import json
import os


class JwSettingsStore:
    """读取和保存应用设置，文件不存在时自动创建默认配置。"""

    DEFAULT_THEME = "catppuccin"
    DEFAULT_DATA = {"theme": DEFAULT_THEME}

    def __init__(self, path=None):
        self.path = path or os.path.join(
            os.path.expanduser("~"), ".Analog_CAD", "setting.json"
        )
        self._data = self._load()

    def _load(self):
        if not os.path.isfile(self.path):
            self._data = dict(self.DEFAULT_DATA)
            self.save()
            return self._data

        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            data = {}

        if not isinstance(data, dict):
            data = {}

        merged = dict(self.DEFAULT_DATA)
        merged.update(data)
        if not isinstance(merged.get("theme"), str) or not merged["theme"]:
            merged["theme"] = self.DEFAULT_THEME
        return merged

    def get_theme(self):
        return self._data.get("theme") or self.DEFAULT_THEME

    def set_theme(self, name):
        if not name or self._data.get("theme") == name:
            return
        self._data["theme"] = name
        self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump(self._data, handle, indent=4, ensure_ascii=False)
        except Exception:
            pass
