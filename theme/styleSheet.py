# -*- coding: utf-8 -*-
import tempfile
from pathlib import Path


class JwStyleSheetBuilder:
    """把 JwTheme 令牌转换为覆盖整套 Qt 控件的应用级 QSS。"""

    ICON_DIR = Path(__file__).resolve().parent.parent / "icon"
    ICON_CACHE_DIR = Path(tempfile.gettempdir()) / "jw_icons"

    FONT_FAMILY = (
        "'Noto Sans CJK SC', 'WenQuanYi Micro Hei', "
        "'Microsoft YaHei', 'DejaVu Sans', sans-serif"
    )
    MONO_FONT_FAMILY = (
        "'JetBrains Mono', 'DejaVu Sans Mono', 'Consolas', monospace"
    )

    @classmethod
    def _icon_image_url(cls, name, color):
        """把 currentColor SVG 按主题色重绘后缓存到临时文件，返回绝对路径。

        QSS 的 subcontrol image 在部分 Qt 构建下不加载 data URI，
        因此写到真实文件；文件名带颜色值，避免主题切换时命中旧缓存。
        """
        src = cls.ICON_DIR / ("%s.svg" % name)
        if not src.is_file():
            return ""
        cls.ICON_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() else "_" for c in color)
        out = cls.ICON_CACHE_DIR / ("%s__%s.svg" % (name, safe))
        if not out.is_file():
            svg = src.read_text(encoding="utf-8").replace("currentColor", color)
            out.write_text(svg, encoding="utf-8")
        return str(out)

    @classmethod
    def application(cls, theme):
        t = theme
        window_start = t.window_gradient_start or t.window_background
        window_end = t.window_gradient_end or window_start
        accent_start = t.accent_gradient_start or t.accent
        accent_end = t.accent_gradient_end or accent_start
        nav_start = t.nav_gradient_start or t.nav_background
        nav_end = t.nav_gradient_end or nav_start
        card_start = t.card_gradient_start or t.surface_alt
        card_end = t.card_gradient_end or card_start
        workspace_background = (
            "transparent" if t.window_gradient_start else t.surface
        )
        combo_arrow_uri = cls._icon_image_url("chevron-down", t.text_secondary)
        return f"""
            /* ---------- 基础 ---------- */
            QWidget {{
                font-family: {cls.FONT_FAMILY};
                font-size: 12px;
                color: {t.text_primary};
            }}
            QMainWindow, QDialog {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 {window_start}, stop:1 {window_end});
            }}
            QLabel {{
                background: transparent;
                color: {t.text_primary};
            }}
            QLabel:disabled {{
                color: {t.text_disabled};
            }}
            QToolTip {{
                background-color: {t.tooltip_background};
                color: {t.tooltip_text};
                border: 1px solid {t.tooltip_border};
                border-radius: 6px;
                padding: 6px 10px;
            }}

            /* ---------- 按钮 ---------- */
            QPushButton {{
                background-color: {t.surface};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                padding: 6px 14px;
                min-height: 16px;
            }}
            QPushButton:hover {{
                background-color: {t.surface_hover};
                border-color: {t.accent};
            }}
            QPushButton:pressed {{
                background-color: {t.surface_pressed};
            }}
            QPushButton:checked {{
                background-color: {t.accent_soft};
                border-color: {t.accent};
                color: {t.accent};
            }}
            QPushButton:disabled {{
                background-color: {t.surface_alt};
                color: {t.text_disabled};
                border-color: {t.border};
            }}
            QPushButton:default {{
                border-color: {t.accent};
            }}
            QPushButton#primaryBtn {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {accent_start}, stop:1 {accent_end});
                color: {t.on_accent};
                border: 1px solid {t.accent};
                font-weight: 600;
            }}
            QPushButton#primaryBtn:hover {{
                background-color: {t.accent_hover};
                border-color: {t.accent_hover};
            }}
            QPushButton#primaryBtn:pressed {{
                background-color: {t.accent_pressed};
                border-color: {t.accent_pressed};
            }}
            QPushButton#dangerBtn {{
                background-color: {t.danger};
                color: {t.on_accent};
                border: 1px solid {t.danger};
            }}
            QCommandLinkButton {{
                background-color: {t.surface};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                padding: 8px 12px;
            }}
            QCommandLinkButton:hover {{
                background-color: {t.surface_hover};
                border-color: {t.accent};
            }}
            QToolButton {{
                background-color: transparent;
                color: {t.text_primary};
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 4px;
            }}
            QToolButton:hover {{
                background-color: {t.surface_hover};
                border-color: {t.border};
            }}
            QToolButton:pressed {{
                background-color: {t.surface_pressed};
            }}
            QToolButton:checked {{
                background-color: {t.accent_soft};
                border-color: {t.accent};
                color: {t.accent};
            }}
            QToolButton:disabled {{
                color: {t.text_disabled};
            }}

            /* ---------- 输入控件 ---------- */
            QLineEdit, QTextEdit, QPlainTextEdit, QTextBrowser,
            QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit, QDateTimeEdit,
            QKeySequenceEdit {{
                background-color: {t.surface};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                padding: 5px 9px;
                selection-background-color: {t.selection_background};
                selection-color: {t.selection_text};
            }}
            QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover,
            QSpinBox:hover, QDoubleSpinBox:hover, QDateEdit:hover,
            QTimeEdit:hover, QDateTimeEdit:hover {{
                border-color: {t.border_strong};
            }}
            QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
            QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus,
            QTimeEdit:focus, QDateTimeEdit:focus {{
                border-color: {t.accent};
            }}
            QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled,
            QSpinBox:disabled, QDoubleSpinBox:disabled {{
                background-color: {t.surface_alt};
                color: {t.text_disabled};
            }}
            QLineEdit[readOnly="true"] {{
                background-color: {t.surface_alt};
                color: {t.text_secondary};
            }}
            QSpinBox::up-button, QDoubleSpinBox::up-button,
            QDateEdit::up-button, QTimeEdit::up-button,
            QDateTimeEdit::up-button {{
                subcontrol-origin: border;
                subcontrol-position: top right;
                width: 18px;
                background-color: {t.surface_alt};
                border-left: 1px solid {t.border};
                border-top-right-radius: 5px;
            }}
            QSpinBox::down-button, QDoubleSpinBox::down-button,
            QDateEdit::down-button, QTimeEdit::down-button,
            QDateTimeEdit::down-button {{
                subcontrol-origin: border;
                subcontrol-position: bottom right;
                width: 18px;
                background-color: {t.surface_alt};
                border-left: 1px solid {t.border};
                border-bottom-right-radius: 5px;
            }}
            QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
            QDateEdit::up-button:hover, QTimeEdit::up-button:hover,
            QDateTimeEdit::up-button:hover,
            QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover,
            QDateEdit::down-button:hover, QTimeEdit::down-button:hover,
            QDateTimeEdit::down-button:hover {{
                background-color: {t.surface_hover};
            }}

            QComboBox, QFontComboBox {{
                background-color: {t.surface};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                padding: 5px 9px;
                min-height: 16px;
            }}
            QComboBox:hover, QFontComboBox:hover {{
                border-color: {t.border_strong};
            }}
            QComboBox:focus {{ border-color: {t.accent}; }}
            QComboBox:disabled, QFontComboBox:disabled {{
                background-color: {t.surface_alt};
                color: {t.text_disabled};
            }}
            QComboBox::drop-down, QFontComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: center right;
                width: 22px;
                border: none;
                background: transparent;
            }}
            QComboBox::down-arrow, QFontComboBox::down-arrow {{
                image: url("{combo_arrow_uri}");
                width: 11px;
                height: 11px;
                margin-right: 10px;
            }}
            QComboBox QAbstractItemView, QFontComboBox QAbstractItemView {{
                background-color: {t.menu_background};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                padding: 4px;
                outline: 0;
                selection-background-color: {t.accent_soft};
                selection-color: {t.accent};
            }}

            QCheckBox, QRadioButton {{
                background: transparent;
                color: {t.text_primary};
                spacing: 8px;
            }}
            QCheckBox:disabled, QRadioButton:disabled {{
                color: {t.text_disabled};
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1px solid {t.border_strong};
                background-color: {t.surface};
            }}
            QCheckBox::indicator:hover {{
                border-color: {t.accent};
            }}
            QCheckBox::indicator:checked {{
                background-color: {t.accent};
                border-color: {t.accent};
            }}
            QCheckBox::indicator:disabled {{
                background-color: {t.surface_alt};
                border-color: {t.border};
            }}
            QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 8px;
                border: 1px solid {t.border_strong};
                background-color: {t.surface};
            }}
            QRadioButton::indicator:hover {{
                border-color: {t.accent};
            }}
            QRadioButton::indicator:checked {{
                background-color: {t.accent};
                /* 保持与未选中态相同的 18px 外框（10px 内容 + 4px 边框），
                   否则选中后指示器变大会挤压文字，导致长文本被截断。 */
                width: 10px;
                height: 10px;
                border: 4px solid {t.accent_soft};
            }}
            QRadioButton::indicator:disabled {{
                background-color: {t.surface_alt};
                border-color: {t.border};
            }}

            /* ---------- 滑块 / 进度 / 显示 ---------- */
            QSlider::groove:horizontal {{
                height: 6px;
                background-color: {t.surface_alt};
                border: 1px solid {t.border};
                border-radius: 3px;
            }}
            QSlider::sub-page:horizontal {{
                background-color: {t.accent};
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
                background-color: {t.surface};
                border: 2px solid {t.accent};
            }}
            QSlider::handle:horizontal:hover {{
                background-color: {t.accent_soft};
            }}
            QSlider::groove:vertical {{
                width: 6px;
                background-color: {t.surface_alt};
                border: 1px solid {t.border};
                border-radius: 3px;
            }}
            QSlider::sub-page:vertical {{
                background-color: {t.surface_alt};
                border-radius: 3px;
            }}
            QSlider::add-page:vertical {{
                background-color: {t.accent};
                border-radius: 3px;
            }}
            QSlider::handle:vertical {{
                height: 14px;
                width: 14px;
                margin: 0 -5px;
                border-radius: 7px;
                background-color: {t.surface};
                border: 2px solid {t.accent};
            }}
            QSlider::handle:vertical:hover {{
                background-color: {t.accent_soft};
            }}
            QProgressBar {{
                background-color: {t.surface_alt};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                height: 16px;
                text-align: center;
            }}
            QProgressBar::chunk {{
                background-color: {t.accent};
                border-radius: 5px;
            }}
            QLCDNumber {{
                background-color: {t.surface};
                color: {t.accent};
                border: 1px solid {t.border};
                border-radius: 6px;
            }}

            /* ---------- 滚动区域与滚动条 ---------- */
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollArea > QWidget > QWidget {{
                background: transparent;
            }}
            QScrollBar:vertical {{
                background-color: {t.scrollbar_background};
                width: 9px;
                border: none;
                border-radius: 4px;
                margin: 2px 1px;
            }}
            QScrollBar::handle:vertical {{
                background-color: {t.scrollbar_handle};
                border-radius: 4px;
                min-height: 28px;
            }}
            QScrollBar::handle:vertical:hover {{
                background-color: {t.scrollbar_handle_hover};
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
                border: none;
                background: none;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: none;
            }}
            QScrollBar:horizontal {{
                background-color: {t.scrollbar_background};
                height: 9px;
                border: none;
                border-radius: 4px;
                margin: 1px 2px;
            }}
            QScrollBar::handle:horizontal {{
                background-color: {t.scrollbar_handle};
                border-radius: 4px;
                min-width: 28px;
            }}
            QScrollBar::handle:horizontal:hover {{
                background-color: {t.scrollbar_handle_hover};
            }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
                width: 0px;
                border: none;
                background: none;
            }}
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
                background: none;
            }}
            QScrollBar::corner {{
                background-color: {t.scrollbar_background};
                border: none;
            }}

            /* ---------- 列表 / 表格 / 树 ---------- */
            QAbstractItemView {{
                background-color: {t.surface};
                alternate-background-color: {t.surface_alt};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                outline: 0;
                selection-background-color: {t.selection_background};
                selection-color: {t.selection_text};
            }}
            QAbstractItemView::item {{
                padding: 4px 8px;
            }}
            QAbstractItemView::item:hover {{
                background-color: {t.surface_hover};
            }}
            QAbstractItemView::item:selected {{
                background-color: {t.selection_background};
                color: {t.selection_text};
            }}
            QListView::item, QListWidget::item {{
                border-radius: 4px;
            }}
            QTableView, QTableWidget {{
                gridline-color: {t.border};
            }}
            QHeaderView {{
                background-color: {t.header_background};
                border: none;
            }}
            QHeaderView::section {{
                background-color: {t.header_background};
                color: {t.text_primary};
                border: none;
                border-right: 1px solid {t.border};
                border-bottom: 1px solid {t.border};
                padding: 6px 10px;
                font-weight: 600;
            }}
            QHeaderView::section:hover {{
                background-color: {t.surface_hover};
            }}
            QTableCornerButton::section {{
                background-color: {t.header_background};
                border: none;
                border-right: 1px solid {t.border};
                border-bottom: 1px solid {t.border};
            }}

            /* ---------- 选项卡 / 分组 ---------- */
            QTabWidget::pane {{
                background-color: {t.surface};
                border: 1px solid {t.border};
                border-radius: 6px;
            }}
            QTabWidget::tab-bar {{
                left: 4px;
            }}
            QTabBar::tab {{
                background-color: {t.surface_alt};
                color: {t.text_secondary};
                border: 1px solid {t.border};
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                padding: 6px 14px;
                margin-right: 2px;
            }}
            QTabBar::tab:hover {{
                background-color: {t.surface_hover};
                color: {t.text_primary};
            }}
            QTabBar::tab:selected {{
                background-color: {t.surface};
                color: {t.accent};
            }}
            QTabBar::tab:disabled {{
                color: {t.text_disabled};
            }}
            /* PEX：参考 Fluent / PyQtDarkTheme 的扁平下划线选项卡 */
            QTabWidget#pexTabs {{
                background: transparent;
                border: none;
            }}
            QTabWidget#pexTabs::pane {{
                background: transparent;
                border: none;
                border-top: 1px solid {t.border};
                border-radius: 0px;
            }}
            QTabBar#pexTabBar {{
                background: transparent;
                border: none;
            }}
            QTabBar#pexTabBar::tab {{
                background: transparent;
                color: {t.text_secondary};
                border: none;
                border-bottom: 2px solid transparent;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                min-width: 76px;
                padding: 10px 18px 9px 18px;
                margin-right: 6px;
                font-weight: 500;
            }}
            QTabBar#pexTabBar::tab:hover {{
                background-color: {t.surface_hover};
                color: {t.text_primary};
            }}
            QTabBar#pexTabBar::tab:selected {{
                background: transparent;
                color: {t.accent};
                border-bottom: 2px solid {t.accent};
                font-weight: 600;
            }}
            QTabBar#pexTabBar::tab:disabled {{
                background: transparent;
                color: {t.text_disabled};
            }}
            QGroupBox {{
                background-color: {t.surface};
                border: 1px solid {t.border};
                border-radius: 8px;
                margin-top: 12px;
                padding: 12px;
                font-weight: 600;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
                color: {t.text_primary};
            }}
            QToolBox::tab {{
                background-color: {t.surface_alt};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                padding: 6px 10px;
            }}
            QToolBox::tab:selected {{
                background-color: {t.accent_soft};
                color: {t.accent};
            }}
            QToolBox::tab:hover {{
                background-color: {t.surface_hover};
            }}

            /* ---------- 菜单 / 工具栏 / 状态栏 ---------- */
            QMenuBar {{
                background-color: {t.surface};
                color: {t.text_primary};
                border-bottom: 1px solid {t.border};
            }}
            QMenuBar::item {{
                background: transparent;
                padding: 4px 10px;
                border-radius: 4px;
            }}
            QMenuBar::item:selected {{
                background-color: {t.accent_soft};
                color: {t.accent};
            }}
            QMenuBar::item:pressed {{
                background-color: {t.surface_pressed};
            }}
            QMenu {{
                background-color: {t.menu_background};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                padding: 4px;
            }}
            QMenu::item {{
                background: transparent;
                padding: 6px 22px 6px 26px;
                border-radius: 4px;
            }}
            QMenu::item:selected {{
                background-color: {t.menu_hover};
                color: {t.accent};
            }}
            QMenu::item:disabled {{
                color: {t.text_disabled};
            }}
            QMenu::separator {{
                height: 1px;
                background-color: {t.border};
                margin: 4px 8px;
            }}
            QMenu::indicator {{
                width: 12px;
                height: 12px;
                border-radius: 6px;
                border: 1px solid {t.border_strong};
                background: transparent;
            }}
            QMenu::indicator:checked {{
                background-color: {t.accent};
                border-color: {t.accent};
            }}
            QToolBar {{
                background-color: {t.surface};
                border: none;
                spacing: 4px;
                padding: 4px;
            }}
            QToolBar::separator {{
                background-color: {t.border};
                width: 1px;
                margin: 4px 6px;
            }}
            QStatusBar {{
                background-color: {t.surface_alt};
                color: {t.text_secondary};
                border-top: 1px solid {t.border};
            }}
            QStatusBar::item {{
                border: none;
            }}

            /* ---------- 停靠 / 分隔 / 杂项 ---------- */
            QSplitter::handle {{
                background-color: {t.border};
            }}
            QSplitter::handle:horizontal {{
                width: 5px;
            }}
            QSplitter::handle:vertical {{
                height: 5px;
            }}
            QSplitter::handle:hover {{
                background-color: {t.accent};
            }}
            QSplitter::handle:pressed {{
                background-color: {t.accent_pressed};
            }}
            QDockWidget {{
                color: {t.text_primary};
                titlebar-close-icon: none;
                titlebar-normal-icon: none;
            }}
            QDockWidget::title {{
                background-color: {t.surface_alt};
                border-bottom: 1px solid {t.border};
                padding: 6px 8px;
            }}
            QMainWindow::separator {{
                background-color: {t.border};
                width: 4px;
                height: 4px;
            }}
            QMainWindow::separator:hover {{
                background-color: {t.accent};
            }}
            QSizeGrip {{
                background: transparent;
            }}
            QRubberBand {{
                border: 1px dashed {t.accent};
                background-color: {t.accent_soft};
            }}
            QCalendarWidget QWidget {{
                background-color: {t.surface};
                color: {t.text_primary};
            }}
            QCalendarWidget QAbstractItemView {{
                background-color: {t.surface};
                selection-background-color: {t.accent};
                selection-color: {t.on_accent};
            }}
            QCalendarWidget QToolButton {{
                background-color: transparent;
                color: {t.text_primary};
                border: none;
            }}
            QCalendarWidget QToolButton:hover {{
                background-color: {t.surface_hover};
            }}
            QGraphicsView {{
                background-color: {t.surface};
                border: 1px solid {t.border};
            }}

            /* ---------- 自定义：标题栏 ---------- */
            QWidget#title_bar {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 {t.title_background}, stop:1 {t.title_background_end});
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
            }}
            QLabel#title_label {{
                color: {t.title_text};
                font-style: italic;
                font-weight: bold;
                font-size: 18px;
            }}
            QPushButton#themeBtn {{
                background-color: transparent;
                color: {t.accent};
                border: 1px solid transparent;
                border-radius: 14px;
                font-size: 15px;
                padding: 0px;
            }}
            QPushButton#themeBtn:hover {{
                background-color: {t.accent_soft};
                border-color: {t.accent};
            }}
            QPushButton#themeBtn:pressed {{
                background-color: {t.surface_pressed};
            }}
            QPushButton#ctrlBtn, QPushButton#closeBtn {{
                background-color: transparent;
                color: {t.text_secondary};
                border: none;
                border-radius: 16px;
                font-size: 15px;
                padding: 0px;
            }}
            QPushButton#ctrlBtn:hover {{
                background-color: {t.surface_hover};
                color: {t.text_primary};
            }}
            QPushButton#ctrlBtn:pressed {{
                background-color: {t.surface_pressed};
            }}
            QPushButton#closeBtn:hover {{
                background-color: {t.danger};
                color: {t.on_accent};
            }}
            QPushButton#closeBtn:pressed {{
                background-color: #C0392B;
                color: {t.on_accent};
            }}

            /* ---------- 自定义：左侧导航 ---------- */
            QWidget#navigation_bar {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 {nav_start}, stop:1 {nav_end});
                border: none;
                border-right: 1px solid {t.border};
            }}
            QScrollArea#navigation_scroll {{
                background: transparent;
                border: none;
            }}
            QScrollArea#navigation_scroll QWidget#qt_scrollarea_viewport {{
                background: transparent;
            }}
            QWidget#navigation_scroll_content {{
                background: transparent;
            }}
            QWidget#navigation_bottom {{
                background: transparent;
            }}
            QWidget#navigation_top {{
                background: transparent;
            }}
            QFrame#navigationDivider {{
                background-color: {t.border};
                border: none;
                margin: 2px 4px;
            }}
            QPushButton#sectionButton {{
                background-color: transparent;
                color: {t.nav_text};
                border: none;
                border-radius: 6px;
                padding: 0px;
                text-align: left;
            }}
            QPushButton#sectionButton:hover {{
                background-color: {t.nav_hover};
                color: {t.text_primary};
            }}
            QPushButton#sectionButton:pressed {{
                background-color: {t.surface_pressed};
            }}
            QLabel#sectionChevron {{
                background: transparent;
            }}
            QLabel#sectionIcon {{
                background: transparent;
            }}
            QLabel#sectionTitle {{
                background: transparent;
                color: {t.nav_text};
                font-size: 12px;
                font-weight: 600;
            }}
            QWidget#section_content {{
                background: transparent;
            }}
            QPushButton#navigation_button {{
                background-color: transparent;
                color: {t.nav_text};
                border: none;
                border-radius: 6px;
                padding: 7px 10px;
                text-align: left;
            }}
            QPushButton#navigation_button:hover {{
                background-color: {t.nav_hover};
                color: {t.text_primary};
            }}
            QPushButton#navigation_button:pressed {{
                background-color: {t.surface_pressed};
            }}
            QPushButton#navigation_button:checked {{
                background-color: {t.nav_selected_background};
                color: {t.nav_selected_text};
                font-weight: 600;
            }}
            QPushButton#navigation_button:checked:hover {{
                background-color: {t.accent_soft};
            }}

            /* ---------- 自定义：功能待上线页 ---------- */
            QFrame#comingSoonIconTile {{
                background-color: {t.accent_soft};
                border: none;
                border-radius: 18px;
            }}
            QLabel#comingSoonBadge {{
                background-color: {t.accent_soft};
                color: {t.accent};
                border: none;
                border-radius: 12px;
                font-size: 9px;
                font-weight: 700;
                letter-spacing: 1.1px;
            }}
            QLabel#comingSoonTitle {{
                color: {t.text_primary};
                font-size: 26px;
                font-weight: 600;
            }}
            QLabel#comingSoonBody {{
                color: {t.text_secondary};
                font-size: 13px;
            }}

            /* ---------- 自定义：欢迎页 ---------- */
            QWidget#welcome_page {{
                background: transparent;
            }}
            QFrame#welcomeHero {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 {accent_start}, stop:1 {accent_end});
                border: none;
                border-radius: 18px;
            }}
            QLabel#welcome_hero_badge {{
                background-color: rgba(255, 255, 255, 0.16);
                color: {t.on_accent};
                border: 1px solid rgba(255, 255, 255, 0.28);
                border-radius: 12px;
                font-size: 9px;
                font-weight: 700;
                letter-spacing: 1.1px;
            }}
            QLabel#welcome_hero_title {{
                background: transparent;
                color: {t.on_accent};
                font-size: 29px;
                font-weight: 700;
            }}
            QLabel#welcome_hero_subtitle {{
                background: transparent;
                color: {t.on_accent};
                font-size: 13px;
            }}
            QFrame#welcomeHeroPanel {{
                background-color: rgba(255, 255, 255, 0.13);
                border: 1px solid rgba(255, 255, 255, 0.24);
                border-radius: 14px;
            }}
            QLabel#welcomeHeroPanelTitle {{
                background: transparent;
                color: {t.on_accent};
                font-size: 9px;
                font-weight: 700;
                letter-spacing: 1.2px;
            }}
            QFrame#welcomeHeroTile {{
                background-color: rgba(255, 255, 255, 0.15);
                border: 1px solid rgba(255, 255, 255, 0.16);
                border-radius: 10px;
            }}
            QLabel#welcomeHeroTileLabel {{
                background: transparent;
                color: {t.on_accent};
                font-size: 10px;
                font-weight: 600;
            }}
            QPushButton#welcomePrimary {{
                background-color: {t.surface};
                color: {t.accent};
                border: none;
                border-radius: 8px;
                padding: 10px 20px;
                font-weight: 600;
            }}
            QPushButton#welcomePrimary:hover {{
                background-color: {t.surface_hover};
            }}
            QPushButton#welcomePrimary:pressed {{
                background-color: {t.surface_pressed};
            }}
            QPushButton#welcomeGhost {{
                background-color: rgba(255, 255, 255, 0.08);
                color: {t.on_accent};
                border: 1px solid rgba(255, 255, 255, 0.42);
                border-radius: 8px;
                padding: 10px 20px;
                font-weight: 600;
            }}
            QPushButton#welcomeGhost:hover {{
                background-color: rgba(255, 255, 255, 0.18);
            }}
            QPushButton#welcomeGhost:pressed {{
                background-color: rgba(255, 255, 255, 0.26);
            }}
            QLabel#welcome_section_title {{
                color: {t.text_primary};
                font-size: 16px;
                font-weight: 600;
            }}
            QLabel#welcome_section_meta {{
                color: {t.text_muted};
                font-size: 9px;
                font-weight: 700;
                letter-spacing: 1.1px;
            }}
            QLabel#welcome_section_subtitle {{
                color: {t.text_muted};
                font-size: 12px;
            }}
            QFrame#welcomeCard {{
                background-color: {t.surface};
                border: 1px solid {t.border};
                border-radius: 14px;
            }}
            QFrame#welcomeCard:hover {{
                border-color: {t.accent};
                background-color: {t.surface_alt};
            }}
            QFrame#welcomeCardIconTile {{
                background-color: {t.accent_soft};
                border: none;
                border-radius: 11px;
            }}
            QLabel#welcomeCardTitle {{
                color: {t.text_primary};
                font-size: 14px;
                font-weight: 600;
            }}
            QLabel#welcomeCardBody {{
                color: {t.text_secondary};
                font-size: 12px;
            }}
            QPushButton#welcomeLink {{
                background-color: transparent;
                border: none;
                color: {t.accent};
                padding: 0px;
                text-align: left;
                font-weight: 600;
            }}
            QPushButton#welcomeLink:hover {{
                color: {t.accent_hover};
            }}
            QFrame#welcomeFooter {{
                background: transparent;
                border: none;
                border-top: 1px solid {t.border};
            }}
            QLabel#welcomeFooterText {{
                color: {t.text_muted};
                font-size: 11px;
            }}

            /* ---------- 自定义：工作区 / 状态栏 ---------- */
            QStackedWidget#workspace_stack {{
                background-color: {workspace_background};
            }}
            QWidget#status_bar {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 {t.status_background}, stop:1 {t.status_background_end});
                border-top: 1px solid {t.border};
                border-bottom-left-radius: 10px;
                border-bottom-right-radius: 10px;
            }}
            QLabel#status_label {{
                color: {t.status_text};
                font-size: 11px;
            }}
            QWidget#resize_handle {{
                background-color: transparent;
            }}
            QLabel#resize_label {{
                color: {t.text_secondary};
                font-size: 11px;
                font-weight: bold;
            }}

            /* ---------- 自定义：功能页 ---------- */
            QLabel#page_eyebrow {{
                color: {t.accent};
                font-size: 10px;
                font-weight: 700;
            }}
            QLabel#page_title {{
                color: {t.text_primary};
                font-size: 28px;
                font-weight: 700;
            }}
            QLabel#page_subtitle {{
                color: {t.text_secondary};
                font-size: 14px;
            }}
            QLabel#page_description {{
                color: {t.text_secondary};
                font-size: 13px;
            }}
            QLabel#page_tip {{
                color: {t.accent};
                background-color: {t.accent_soft};
                border-radius: 8px;
                padding: 12px 24px;
                font-size: 13px;
            }}
            QLabel#page_version {{
                color: {t.text_muted};
                font-size: 11px;
            }}
            QLabel#page_card_title {{
                color: {t.text_primary};
                font-size: 15px;
                font-weight: 600;
            }}
            QLabel#page_card_body {{
                color: {t.text_secondary};
                font-size: 12px;
            }}
            QFrame#page_card {{
                background-color: {t.surface_alt};
                border: 1px solid {t.border};
                border-radius: 12px;
            }}
            QFrame#page_accent_line {{
                background-color: {t.accent};
                border: none;
            }}

            /* ---------- 自定义：AI 聊天 ---------- */
            QScrollArea#chat_scroll {{
                background: transparent;
                border: none;
            }}
            QScrollArea#chat_scroll QWidget#qt_scrollarea_viewport {{
                background: transparent;
            }}
            QWidget#chat_messages {{
                background: transparent;
            }}
            QLineEdit#chat_input {{
                background-color: {t.surface};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 8px;
                padding: 6px 12px;
            }}
            QLineEdit#chat_input:focus {{
                border-color: {t.accent};
            }}
            QLabel#chat_bubble_user {{
                background-color: {t.accent};
                color: {t.on_accent};
                border: 1px solid {t.accent};
                border-radius: 10px;
                padding: 9px 13px;
                font-size: 12px;
            }}
            QLabel#chat_bubble_assistant {{
                background-color: {t.surface_alt};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 10px;
                padding: 9px 13px;
                font-size: 12px;
            }}

            /* ---------- 自定义：PEX 页面 ---------- */
            QWidget#pex_page,
            QWidget#settings_page {{
                background: transparent;
            }}
            QWidget#lvs_option_content,
            QWidget#lvs_option_grid,
            QWidget#lvs_option_rb_wrapper,
            QWidget#corner_list_widget,
            QWidget#virtual_connect_widget,
            QWidget#text_depth_widget,
            QWidget#power_extract_widget,
            QWidget#extract_mode_widget,
            QWidget#couple_mode_widget {{
                background: transparent;
            }}
            QGroupBox#pexGroup,
            QGroupBox#settingsGroup {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 {card_start}, stop:1 {card_end});
                border: 1px solid {t.border};
                border-radius: 8px;
                margin-top: 12px;
                padding: 12px;
                font-weight: 600;
            }}
            QGroupBox#pexGroup::title,
            QGroupBox#settingsGroup::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
                color: {t.accent};
            }}
            QLabel#hintLabel {{
                color: {t.text_muted};
                background: transparent;
            }}
            QLineEdit#logPathEditor {{
                background: transparent;
                border: none;
                color: {t.text_secondary};
                padding: 2px 4px;
            }}
            QPlainTextEdit#logView {{
                background-color: {t.surface_alt};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
            }}
        """
