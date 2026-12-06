# -*- coding: utf-8 -*-
"""设置页面：修改默认风格并持久化到用户目录。"""

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)


class JwSettingsPage(QWidget):
    """应用设置页，目前提供默认风格选择。"""

    themeSelected = pyqtSignal(str)

    def __init__(
        self, theme_manager, current_theme, settings_path="", parent=None
    ):
        super().__init__(parent)
        self.setObjectName("settings_page")
        self.theme_manager = theme_manager
        self.settings_path = settings_path
        self._build_ui()
        self.set_current_theme(current_theme)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 32, 36, 32)
        layout.setSpacing(10)

        eyebrow = QLabel("APPLICATION")
        eyebrow.setObjectName("page_eyebrow")
        layout.addWidget(eyebrow)

        title = QLabel("Settings")
        title.setObjectName("page_title")
        layout.addWidget(title)

        subtitle = QLabel(
            "Preferences file: %s"
            % (self.settings_path or "~/.Analog_CAD/setting.json")
        )
        subtitle.setObjectName("page_subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        layout.addSpacing(16)

        group = QGroupBox("Appearance")
        group.setObjectName("settingsGroup")
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(4, 10, 4, 6)
        group_layout.setSpacing(10)

        row = QHBoxLayout()
        row.setSpacing(10)
        label = QLabel("Default theme:")
        label.setMinimumWidth(130)
        row.addWidget(label)

        self.theme_combo = QComboBox()
        self.theme_combo.setMinimumWidth(240)
        for name in self.theme_manager.theme_names():
            theme = self.theme_manager.get_theme(name)
            self.theme_combo.addItem(theme.display_name, name)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        row.addWidget(self.theme_combo)
        row.addStretch()
        group_layout.addLayout(row)

        hint = QLabel(
            "切换后立即生效，并写入 setting.json 作为下次启动的默认风格。"
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        group_layout.addWidget(hint)

        layout.addWidget(group)
        layout.addStretch()

    def set_current_theme(self, name):
        index = self.theme_combo.findData(name)
        if index < 0:
            return
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentIndex(index)
        self.theme_combo.blockSignals(False)

    def _on_theme_changed(self, index):
        name = self.theme_combo.itemData(index)
        if name:
            self.themeSelected.emit(name)
