# -*- coding: utf-8 -*-
"""欢迎页：主功能模块导航、工作流视觉与版本信息。"""

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from widget.icons import JwIconProvider


class JwWelcomePage(QWidget):
    """Compact module launcher; each card opens a section's first page."""

    openModuleRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("welcome_page")
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 22, 36, 16)
        layout.setSpacing(12)

        layout.addWidget(self._create_hero())
        layout.addSpacing(2)

        section_header = QHBoxLayout()
        section_title = QLabel("Workspace modules")
        section_title.setObjectName("welcome_section_title")
        section_header.addWidget(section_title)
        section_header.addStretch()
        section_meta = QLabel("9 MODULES")
        section_meta.setObjectName("welcome_section_meta")
        section_header.addWidget(section_meta)
        layout.addLayout(section_header)

        section_subtitle = QLabel(
            "Choose a main module to expand it and open its first tool."
        )
        section_subtitle.setObjectName("welcome_section_subtitle")
        layout.addWidget(section_subtitle)

        modules = [
            (
                "verify_rc",
                "verify-color",
                "Verify & RC",
                "Run parasitic extraction and inspect R/C results.",
            ),
            (
                "schematic",
                "schematic-color",
                "Schematic",
                "Capture devices, wiring and circuit connectivity.",
            ),
            (
                "layout",
                "layout-color",
                "Layout",
                "Review floorplanning, placement and routing.",
            ),
            (
                "simulation",
                "simulation-color",
                "Simulation",
                "Configure analyses and review simulation results.",
            ),
            (
                "import",
                "import-color",
                "Import",
                "Bring external design data into the workspace.",
            ),
            (
                "export",
                "export-color",
                "Export",
                "Package and deliver workspace design data.",
            ),
            (
                "regression",
                "regression-color",
                "Regression",
                "Track test runs and verification results.",
            ),
            (
                "signoff",
                "signoff-color",
                "Signoff",
                "Review final checks and release readiness.",
            ),
            (
                "ai",
                "chat-color",
                "AI Assistant",
                "Get help with flows, scripts and debugging.",
            ),
        ]
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for index, module in enumerate(modules):
            row, column = divmod(index, 3)
            grid.addWidget(self._create_card(*module), row, column)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        layout.addLayout(grid)
        layout.addStretch()
        layout.addWidget(self._create_footer())

    def _create_hero(self):
        hero = QFrame()
        hero.setObjectName("welcomeHero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(34, 24, 30, 24)
        hero_layout.setSpacing(28)

        left = QVBoxLayout()
        left.setSpacing(10)

        badge = QLabel("ANALOG DESIGN WORKSPACE")
        badge.setObjectName("welcome_hero_badge")
        badge.setFixedSize(198, 26)
        badge.setAlignment(Qt.AlignCenter)
        left.addWidget(badge)

        title = QLabel("Welcome to Analog CAD\nYour analog design workspace.")
        title.setObjectName("welcome_hero_title")
        title.setWordWrap(True)
        left.addWidget(title)

        subtitle = QLabel(
            "Capture designs, review layout, extract parasitics and run "
            "regressions — with an AI assistant alongside."
        )
        subtitle.setObjectName("welcome_hero_subtitle")
        subtitle.setWordWrap(True)
        left.addWidget(subtitle)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)

        primary = QPushButton("Open Schematic")
        primary.setObjectName("welcomePrimary")
        primary.setCursor(Qt.PointingHandCursor)
        primary.clicked.connect(
            lambda: self.openModuleRequested.emit("schematic")
        )
        buttons.addWidget(primary)

        ghost = QPushButton("Chat with AI")
        ghost.setObjectName("welcomeGhost")
        ghost.setCursor(Qt.PointingHandCursor)
        ghost.clicked.connect(lambda: self.openModuleRequested.emit("ai"))
        buttons.addWidget(ghost)
        buttons.addStretch()

        left.addSpacing(4)
        left.addLayout(buttons)
        hero_layout.addLayout(left, 1)
        hero_layout.addWidget(self._create_workflow_panel())
        return hero

    def _create_workflow_panel(self):
        panel = QFrame()
        panel.setObjectName("welcomeHeroPanel")
        panel.setFixedWidth(230)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(16, 14, 16, 14)
        panel_layout.setSpacing(8)

        caption = QLabel("YOUR WORKFLOW")
        caption.setObjectName("welcomeHeroPanelTitle")
        panel_layout.addWidget(caption)

        tiles = QGridLayout()
        tiles.setSpacing(8)
        workflow = [
            ("schematic-color", "Schematic"),
            ("layout-color", "Layout"),
            ("simulation-color", "Simulation"),
            ("signoff-color", "Signoff"),
        ]
        for index, (icon_name, title) in enumerate(workflow):
            row, column = divmod(index, 2)
            tiles.addWidget(
                self._create_workflow_tile(icon_name, title), row, column
            )
        panel_layout.addLayout(tiles)
        return panel

    def _create_workflow_tile(self, icon_name, title):
        tile = QFrame()
        tile.setObjectName("welcomeHeroTile")
        tile.setMinimumHeight(58)
        tile_layout = QVBoxLayout(tile)
        tile_layout.setContentsMargins(8, 6, 8, 6)
        tile_layout.setSpacing(2)

        icon = QLabel()
        icon.setAlignment(Qt.AlignCenter)
        icon.setPixmap(
            JwIconProvider.load(icon_name, size=24).pixmap(QSize(24, 24))
        )
        tile_layout.addWidget(icon)

        label = QLabel(title)
        label.setObjectName("welcomeHeroTileLabel")
        label.setAlignment(Qt.AlignCenter)
        tile_layout.addWidget(label)
        return tile

    def _create_card(self, module_key, icon_name, title, tooltip):
        card = QFrame()
        card.setObjectName("welcomeCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        card.setAttribute(Qt.WA_Hover, True)
        card.setMinimumHeight(96)
        card.setToolTip(tooltip)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 10)
        card_layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(10)

        icon_tile = QFrame()
        icon_tile.setObjectName("welcomeCardIconTile")
        icon_tile.setFixedSize(34, 34)
        icon_layout = QHBoxLayout(icon_tile)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon = QLabel()
        icon.setAlignment(Qt.AlignCenter)
        icon.setPixmap(
            JwIconProvider.load(icon_name, size=22).pixmap(QSize(22, 22))
        )
        icon_layout.addWidget(icon)
        header.addWidget(icon_tile)

        title_label = QLabel(title)
        title_label.setObjectName("welcomeCardTitle")
        title_label.setWordWrap(True)
        header.addWidget(title_label, 1)
        card_layout.addLayout(header)
        card_layout.addStretch()

        link = QPushButton("Open  →")
        link.setObjectName("welcomeLink")
        link.setCursor(Qt.PointingHandCursor)
        link.setToolTip(tooltip)
        link.clicked.connect(
            lambda _checked=False, key=module_key:
            self.openModuleRequested.emit(key)
        )
        card_layout.addWidget(link)
        return card

    def _create_footer(self):
        footer = QFrame()
        footer.setObjectName("welcomeFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 10, 0, 0)
        footer_layout.setSpacing(12)

        version = QLabel("Analog CAD  ·  Version 0.1.0")
        version.setObjectName("welcomeFooterText")
        footer_layout.addWidget(version)
        footer_layout.addStretch()

        contact = QLabel("Contact: support@analogcad.com")
        contact.setObjectName("welcomeFooterText")
        footer_layout.addWidget(contact)
        return footer
