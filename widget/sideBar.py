# -*- coding: utf-8 -*-
from dataclasses import dataclass

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from widget.icons import JwIconProvider
from widget.navigation import JwNavigationBar


@dataclass(frozen=True)
class JwPageDefinition:
    key: str
    page_factory: object
    show_in_navigation: bool = False


class JwComingSoonPage(QWidget):
    """功能尚未上线时展示的居中型说明页。"""

    def __init__(self, title, icon_name, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 36, 40, 36)
        layout.setSpacing(14)
        layout.addStretch()

        icon_tile = QFrame()
        icon_tile.setObjectName("comingSoonIconTile")
        icon_tile.setFixedSize(72, 72)
        icon_layout = QHBoxLayout(icon_tile)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon = QLabel()
        icon.setAlignment(Qt.AlignCenter)
        icon.setPixmap(
            JwIconProvider.load(icon_name, size=42).pixmap(QSize(42, 42))
        )
        icon_layout.addWidget(icon)
        layout.addWidget(icon_tile, 0, Qt.AlignHCenter)

        badge = QLabel("COMING SOON")
        badge.setObjectName("comingSoonBadge")
        badge.setFixedSize(132, 26)
        badge.setAlignment(Qt.AlignCenter)
        layout.addWidget(badge, 0, Qt.AlignHCenter)

        title_label = QLabel("%s is on the way" % title)
        title_label.setObjectName("comingSoonTitle")
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)

        body = QLabel(
            "This module is under development.\n"
            "The feature will be available in an upcoming release."
        )
        body.setObjectName("comingSoonBody")
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignCenter)
        body.setFixedWidth(520)
        body.setMinimumHeight(48)
        layout.addWidget(body, 0, Qt.AlignHCenter)
        layout.addStretch()


class JwSideBar(QWidget):
    """左侧折叠导航 + 可拖动分隔条 + 右侧懒加载页面堆叠。"""

    pageChanged = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sections = {}
        self._definitions = {}
        self._pages = {}
        self._current_key = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Horizontal, self)
        self.splitter.setObjectName("workspace_splitter")
        self.splitter.setHandleWidth(5)
        self.splitter.setChildrenCollapsible(False)

        self.navigation = JwNavigationBar(self)
        self.navigation.setMinimumWidth(150)
        self.navigation.setMaximumWidth(400)

        self.stack = QStackedWidget(self)
        self.stack.setObjectName("workspace_stack")
        self.stack.setMinimumWidth(360)

        self.splitter.addWidget(self.navigation)
        self.splitter.addWidget(self.stack)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([160, 840])

        layout.addWidget(self.splitter)

        self.navigation.pageRequested.connect(self.show_page)
        self.stack.currentChanged.connect(self._sync_current_page)

    def register_section(self, key, title, icon_name="", expanded=True):
        if key in self._sections:
            raise ValueError("Duplicate section key: %s" % key)
        section = self.navigation.add_section(key, title, icon_name, expanded)
        self._sections[key] = section
        return section

    def register_page(
        self,
        key,
        title,
        page_factory,
        icon_name="",
        tooltip="",
        section=None,
        pinned_bottom=False,
        pinned_top=False,
    ):
        if not key:
            raise ValueError("A page key is required")
        if key in self._definitions:
            raise ValueError("Duplicate page key: %s" % key)
        if section is not None and section not in self._sections:
            raise ValueError("Unknown section: %s" % section)
        if section and (pinned_bottom or pinned_top):
            raise ValueError("A page cannot be both in a section and pinned")
        if pinned_bottom and pinned_top:
            raise ValueError("A page cannot be pinned to both top and bottom")
        definition = JwPageDefinition(
            key=key,
            page_factory=page_factory,
            show_in_navigation=bool(section or pinned_bottom or pinned_top),
        )
        self._definitions[key] = definition
        if section:
            self.navigation.add_item(section, key, title, icon_name, tooltip)
        elif pinned_top:
            self.navigation.add_top_item(key, title, icon_name, tooltip)
        elif pinned_bottom:
            self.navigation.add_bottom_item(key, title, icon_name, tooltip)
        return definition

    def show_page(self, key):
        definition = self._definitions[key]
        page = self._pages.get(key)
        if page is None:
            page = definition.page_factory()
            if not isinstance(page, QWidget):
                raise TypeError("Page factory must return a QWidget")
            page.setObjectName("jw_page_%s" % key)
            page.setProperty("jwPageKey", key)
            page.setAttribute(Qt.WA_StyledBackground, True)
            self._pages[key] = page
            self.stack.addWidget(page)

        self.stack.setCurrentWidget(page)
        self._current_key = key
        self.navigation.set_current(key if definition.show_in_navigation else None)
        return page

    def show_section(self, section_key):
        section = self.navigation.section(section_key)
        section.set_expanded(True)
        first_key = section.first_key()
        if first_key:
            return self.show_page(first_key)
        return None

    def page_for_key(self, key):
        return self._pages.get(key)

    def is_page_created(self, key):
        return key in self._pages

    def current_key(self):
        return self._current_key

    def _sync_current_page(self, index):
        page = self.stack.widget(index)
        if page is None:
            return
        key = page.property("jwPageKey")
        if key not in self._definitions:
            return
        self._current_key = key
        definition = self._definitions[key]
        self.navigation.set_current(key if definition.show_in_navigation else None)
        self.pageChanged.emit(key)
