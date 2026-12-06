# -*- coding: utf-8 -*-
from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from widget.icons import JwIconProvider


class JwNavigationButton(QPushButton):
    def __init__(self, key, title, icon_name="", parent=None):
        super().__init__(parent)
        self.key = key
        self.icon_name = icon_name
        self.setObjectName("navigation_button")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(32)
        self.setIconSize(QSize(18, 18))
        self.setText(title)

    def setChecked(self, checked):
        super().setChecked(checked)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def refresh_icon(self, color):
        if self.icon_name:
            self.setIcon(JwIconProvider.load(self.icon_name, color, 18))


class JwCollapsibleSection(QWidget):
    """左侧导航中的一个可折叠主项，内容区承载该功能的子按钮。"""

    def __init__(self, key, title, icon_name="", expanded=True, parent=None):
        super().__init__(parent)
        self.key = key
        self._title = title
        self._icon_name = icon_name
        self._expanded = expanded
        self._buttons = {}
        self._icon_color = "#5B6B7C"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.header = QPushButton()
        self.header.setObjectName("sectionButton")
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.setMinimumHeight(36)
        layout.addWidget(self.header)

        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(8, 0, 10, 0)
        header_layout.setSpacing(8)

        self._chevron_label = QLabel()
        self._chevron_label.setObjectName("sectionChevron")
        self._chevron_label.setFixedSize(14, 14)
        self._chevron_label.setAlignment(Qt.AlignCenter)
        self._chevron_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self._icon_label = QLabel()
        self._icon_label.setObjectName("sectionIcon")
        self._icon_label.setFixedSize(20, 20)
        self._icon_label.setAlignment(Qt.AlignCenter)
        self._icon_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self._title_label = QLabel(title)
        self._title_label.setObjectName("sectionTitle")
        self._title_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        header_layout.addWidget(self._chevron_label)
        header_layout.addWidget(self._icon_label)
        header_layout.addWidget(self._title_label, 1)

        self.content = QWidget()
        self.content.setObjectName("section_content")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(12, 2, 0, 4)
        self.content_layout.setSpacing(2)
        layout.addWidget(self.content)

        self.header.clicked.connect(self.toggle)
        self.refresh_icons(self._icon_color)
        self.content.setVisible(self._expanded)

    def _refresh_header(self):
        icon_name = "chevron-down" if self._expanded else "chevron-right"
        pixmap = JwIconProvider.load(
            icon_name, self._icon_color, 12
        ).pixmap(QSize(12, 12))
        self._chevron_label.setPixmap(pixmap)

    def set_expanded(self, expanded):
        self._expanded = bool(expanded)
        self.content.setVisible(self._expanded)
        self._refresh_header()

    def is_expanded(self):
        return self._expanded

    def toggle(self):
        self.set_expanded(not self._expanded)

    def add_button(self, key, title, icon_name="", tooltip=""):
        button = JwNavigationButton(key, title, icon_name, self.content)
        button.setToolTip(tooltip or title)
        self._buttons[key] = button
        self.content_layout.addWidget(button)
        return button

    def contains(self, key):
        return key in self._buttons

    def first_key(self):
        return next(iter(self._buttons), None)

    def refresh_icons(self, color):
        self._icon_color = color
        if self._icon_name:
            self._icon_label.setPixmap(
                JwIconProvider.load(self._icon_name, color, 18).pixmap(
                    QSize(18, 18)
                )
            )
            self._icon_label.setVisible(True)
        else:
            self._icon_label.setVisible(False)
        self._refresh_header()
        for button in self._buttons.values():
            button.refresh_icon(color)


class JwNavigationBar(QWidget):
    pageRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("navigation_bar")
        self.setMinimumWidth(150)
        self._sections = {}
        self._buttons = {}
        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        self.top_bar = QWidget()
        self.top_bar.setObjectName("navigation_top")
        self._top_layout = QVBoxLayout(self.top_bar)
        self._top_layout.setContentsMargins(0, 0, 0, 0)
        self._top_layout.setSpacing(2)
        self.top_bar.setVisible(False)
        layout.addWidget(self.top_bar)

        self._top_divider = QFrame()
        self._top_divider.setObjectName("navigationDivider")
        self._top_divider.setFixedHeight(1)
        self._top_divider.setVisible(False)
        layout.addWidget(self._top_divider)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("navigation_scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        container = QWidget()
        container.setObjectName("navigation_scroll_content")
        self._section_layout = QVBoxLayout(container)
        self._section_layout.setContentsMargins(0, 0, 0, 0)
        self._section_layout.setSpacing(4)
        self._section_layout.addStretch()
        self.scroll.setWidget(container)
        layout.addWidget(self.scroll, 1)

        self.bottom_bar = QWidget()
        self.bottom_bar.setObjectName("navigation_bottom")
        self._bottom_layout = QVBoxLayout(self.bottom_bar)
        self._bottom_layout.setContentsMargins(0, 6, 0, 0)
        self._bottom_layout.setSpacing(2)
        layout.addWidget(self.bottom_bar)

    def add_section(self, key, title, icon_name="", expanded=True):
        if key in self._sections:
            raise ValueError("Duplicate section key: %s" % key)
        section = JwCollapsibleSection(
            key, title, icon_name, expanded, self
        )
        self._sections[key] = section
        index = self._section_layout.count() - 1
        self._section_layout.insertWidget(index, section)
        return section

    def add_item(self, section_key, key, title, icon_name="", tooltip=""):
        if section_key not in self._sections:
            raise ValueError("Unknown section: %s" % section_key)
        if key in self._buttons:
            raise ValueError("Duplicate navigation key: %s" % key)
        button = self._sections[section_key].add_button(
            key, title, icon_name, tooltip
        )
        self._register_button(button, key)
        return button

    def add_top_item(self, key, title, icon_name="", tooltip=""):
        if key in self._buttons:
            raise ValueError("Duplicate navigation key: %s" % key)
        button = JwNavigationButton(key, title, icon_name, self.top_bar)
        button.setToolTip(tooltip or title)
        self._top_layout.addWidget(button)
        self._register_button(button, key)
        self.top_bar.setVisible(True)
        self._top_divider.setVisible(True)
        return button

    def add_bottom_item(self, key, title, icon_name="", tooltip=""):
        if key in self._buttons:
            raise ValueError("Duplicate navigation key: %s" % key)
        button = JwNavigationButton(key, title, icon_name, self.bottom_bar)
        button.setToolTip(tooltip or title)
        self._bottom_layout.addWidget(button)
        self._register_button(button, key)
        return button

    def _register_button(self, button, key):
        self._buttons[key] = button
        self._button_group.addButton(button)
        button.clicked.connect(
            lambda _checked=False, page_key=key: self.pageRequested.emit(page_key)
        )

    def set_current(self, key):
        self._button_group.setExclusive(False)
        for button_key, button in self._buttons.items():
            button.setChecked(button_key == key)
        self._button_group.setExclusive(True)
        if key:
            for section in self._sections.values():
                if section.contains(key):
                    section.set_expanded(True)
                    break

    def current_key(self):
        for key, button in self._buttons.items():
            if button.isChecked():
                return key
        return None

    def section(self, key):
        return self._sections[key]

    def sections(self):
        return list(self._sections.values())

    def bottom_buttons(self):
        return [self._bottom_layout.itemAt(i).widget()
                for i in range(self._bottom_layout.count())]

    def top_buttons(self):
        return [self._top_layout.itemAt(i).widget()
                for i in range(self._top_layout.count())]

    def refresh_icons(self, color):
        for section in self._sections.values():
            section.refresh_icons(color)
        for button in self._buttons.values():
            parent = button.parent()
            if parent is self.bottom_bar or parent is self.top_bar:
                button.refresh_icon(color)
