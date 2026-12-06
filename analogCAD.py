import sys

from PyQt5.QtCore import QPoint, QRect, QSize, Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QApplication,
    QDesktopWidget,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from func.processManager import JwProcessManager
from func.settingsStore import JwSettingsStore
from theme.theme import JwThemeManager
from vir.pv_rc.pex import JwPexPage
from widget.aiChat import JwAiChatPage
from widget.icons import JwIconProvider
from widget.settings import JwSettingsPage
from widget.sideBar import JwComingSoonPage, JwSideBar
from widget.welcome import JwWelcomePage


class JwAnalogCadTitleWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_app = parent
        self.setObjectName("title_bar")
        self.setFixedHeight(44)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 12, 0)
        layout.setSpacing(8)

        self.title_label = QLabel("Analog_CAD")
        self.title_label.setObjectName("title_label")
        self.title_label.setMouseTracking(True)

        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("themeBtn")
        self.theme_btn.setFixedSize(28, 28)
        self.theme_btn.setIconSize(QSize(18, 18))
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setToolTip("Switch interface theme")
        self.theme_btn.clicked.connect(self._show_theme_menu)

        self.min_btn = QPushButton()
        self.max_btn = QPushButton()
        self.close_btn = QPushButton()

        for btn in (self.min_btn, self.max_btn, self.close_btn):
            btn.setFixedSize(32, 32)
            btn.setIconSize(QSize(14, 14))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setObjectName("ctrlBtn")

        self.close_btn.setObjectName("closeBtn")

        layout.addWidget(self.title_label)
        layout.addStretch()
        layout.addWidget(self.theme_btn)
        layout.addWidget(self.min_btn)
        layout.addWidget(self.max_btn)
        layout.addWidget(self.close_btn)

        self.min_btn.clicked.connect(self.parent_app.showMinimized)
        self.max_btn.clicked.connect(self.toggle_maximize)
        self.close_btn.clicked.connect(self.parent_app.close)

        self.dragging = False
        self.drag_position = QPoint()

        self.resizing = False
        self.resize_start_pos = QPoint()
        self.resize_start_geometry = None
        self.resize_area_size = 12
        self._icon_theme = None

        theme_manager = getattr(self.parent_app, "theme_manager", None)
        if theme_manager is not None:
            self.refresh_icons(
                theme_manager.get_theme(theme_manager.current_theme)
            )

    def refresh_icons(self, theme):
        self._icon_theme = theme
        self.theme_btn.setIcon(JwIconProvider.load("palette", theme.accent, 18))
        self.min_btn.setIcon(
            JwIconProvider.load("window-min", theme.text_secondary, 14)
        )
        self.close_btn.setIcon(
            JwIconProvider.load("window-close", theme.text_secondary, 14)
        )
        self._update_max_icon()

    def _update_max_icon(self):
        color = self._icon_theme.text_secondary if self._icon_theme else "#5B6B7C"
        icon_name = (
            "window-restore"
            if self.parent_app.isMaximized()
            else "window-max"
        )
        self.max_btn.setIcon(JwIconProvider.load(icon_name, color, 14))

    def _show_theme_menu(self):
        if hasattr(self.parent_app, "show_theme_menu"):
            self.parent_app.show_theme_menu(self.theme_btn)

    def toggle_maximize(self):
        if self.parent_app.isMaximized():
            self.parent_app.showNormal()
        else:
            self.parent_app.showMaximized()
        self._update_max_icon()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            resize_rect = QRect(0, 0, self.resize_area_size, self.resize_area_size)
            if resize_rect.contains(event.pos()):
                self.resizing = True
                self.resize_start_pos = event.globalPos()
                self.resize_start_geometry = self.parent_app.geometry()
                event.accept()
                return
            self.dragging = True
            self.drag_position = event.globalPos() - self.parent_app.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        resize_rect = QRect(0, 0, self.resize_area_size, self.resize_area_size)
        if resize_rect.contains(event.pos()):
            self.setCursor(Qt.SizeFDiagCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

        if self.resizing and event.buttons() == Qt.LeftButton:
            delta = event.globalPos() - self.resize_start_pos
            new_width = max(400, self.resize_start_geometry.width() - delta.x())
            new_height = max(300, self.resize_start_geometry.height() - delta.y())
            new_x = self.resize_start_geometry.x() + delta.x()
            new_y = self.resize_start_geometry.y() + delta.y()
            self.parent_app.setGeometry(new_x, new_y, new_width, new_height)
            event.accept()
        elif self.dragging and event.buttons() == Qt.LeftButton:
            self.parent_app.move(event.globalPos() - self.drag_position)
            event.accept()

    def mouseReleaseEvent(self, event):
        self.dragging = False
        self.resizing = False
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self.toggle_maximize()


class JwAnalogCadApp(QMainWindow):
    def __init__(self, ws=None):
        super().__init__()
        self.ws = ws
        self.process_manager = JwProcessManager()
        self._cleanup_started = False
        self.settings = JwSettingsStore()
        self.theme_manager = JwThemeManager()
        theme_name = self.settings.get_theme()
        if theme_name not in self.theme_manager.theme_names():
            theme_name = JwSettingsStore.DEFAULT_THEME
            self.settings.set_theme(theme_name)
        self.theme_manager.apply(theme_name)

        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setGeometry(100, 100, 1100, 900)
        window_size = self.geometry()
        screen = QDesktopWidget().screenGeometry()
        x = (screen.width() - window_size.width()) // 2
        y = (screen.height() - window_size.height()) // 2
        self.move(x, y)

        self.resizing = False
        self.resize_start_pos = QPoint()
        self.resize_start_geometry = None
        self.resize_area_size = 10
        self.init_ui()

    def init_ui(self):
        main_widget = QWidget()
        main_layout = QVBoxLayout(main_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = JwAnalogCadTitleWidget(self)
        main_layout.addWidget(self.title_bar)

        self.create_workspace()
        main_layout.addWidget(self.sidebar)

        self.status_bar = QWidget()
        self.status_bar.setObjectName("status_bar")
        self.status_bar.setFixedHeight(30)
        status_layout = QHBoxLayout(self.status_bar)
        status_layout.setContentsMargins(10, 0, 0, 0)
        status_layout.setSpacing(10)

        self.status_label = QLabel(
            "Ready   |   Theme: %s"
            % self.theme_manager.get_theme(self.theme_manager.current_theme).display_name
        )
        self.status_label.setObjectName("status_label")
        status_layout.addWidget(self.status_label)

        self.resize_handle = QWidget()
        self.resize_handle.setObjectName("resize_handle")
        self.resize_handle.setFixedSize(20, 20)
        resize_layout = QHBoxLayout(self.resize_handle)
        resize_layout.setContentsMargins(2, 2, 2, 2)

        self.resize_label = QLabel("↘↖")
        self.resize_label.setObjectName("resize_label")
        self.resize_label.setAlignment(Qt.AlignCenter)
        resize_layout.addWidget(self.resize_label)

        self.resize_handle.setCursor(Qt.SizeFDiagCursor)
        status_layout.addStretch()
        status_layout.addWidget(self.resize_handle)

        main_layout.addWidget(self.status_bar)
        self.setCentralWidget(main_widget)

    def create_workspace(self):
        self.sidebar = JwSideBar(self)

        self.sidebar.register_section(
            "verify_rc", "Verify & RC", "verify-color", expanded=False
        )
        self.sidebar.register_section(
            "schematic", "Schematic", "schematic-color", expanded=False
        )
        self.sidebar.register_section(
            "layout", "Layout", "layout-color", expanded=False
        )
        self.sidebar.register_section(
            "simulation", "Simulation", "simulation-color", expanded=False
        )
        self.sidebar.register_section(
            "import", "Import", "import-color", expanded=False
        )
        self.sidebar.register_section(
            "export", "Export", "export-color", expanded=False
        )
        self.sidebar.register_section(
            "regression", "Regression", "regression-color", expanded=False
        )
        self.sidebar.register_section(
            "signoff", "Signoff", "signoff-color", expanded=False
        )
        self.sidebar.register_section(
            "ai", "AI Assistant", "ai-color", expanded=False
        )

        self.sidebar.register_page(
            "welcome",
            "Welcome",
            self.create_welcome_page,
            icon_name="home-color",
            tooltip="Welcome to Analog CAD",
            pinned_top=True,
        )
        self.sidebar.register_page(
            "pex",
            "PEX",
            self.create_pex_page,
            icon_name="emoji-fire",
            tooltip="Post-layout parasitic extraction",
            section="verify_rc",
        )
        self.sidebar.register_page(
            "schematic",
            "Editor",
            self.create_schematic_page,
            icon_name="schematic-editor-color",
            tooltip="Circuit schematic editor",
            section="schematic",
        )
        self.sidebar.register_page(
            "layout",
            "Editor",
            self.create_layout_page,
            icon_name="layout-editor-color",
            tooltip="Physical layout editor",
            section="layout",
        )
        self.sidebar.register_page(
            "simulation",
            "Runs",
            self.create_simulation_page,
            icon_name="simulation-runs-color",
            tooltip="Simulation runs and results",
            section="simulation",
        )
        self.sidebar.register_page(
            "signoff",
            "Checks",
            self.create_signoff_page,
            icon_name="signoff-checks-color",
            tooltip="Signoff checks and waivers",
            section="signoff",
        )
        self.sidebar.register_page(
            "import",
            "Files",
            self.create_import_page,
            icon_name="import-files-color",
            tooltip="Import design data",
            section="import",
        )
        self.sidebar.register_page(
            "export",
            "Files",
            self.create_export_page,
            icon_name="export-files-color",
            tooltip="Export design data",
            section="export",
        )
        self.sidebar.register_page(
            "regression",
            "Runs",
            self.create_regression_page,
            icon_name="regression-runs-color",
            tooltip="Regression test runs and results",
            section="regression",
        )
        self.sidebar.register_page(
            "ai_chat",
            "AI Chat",
            self.create_ai_chat_page,
            icon_name="chat-color",
            tooltip="AI chat assistant",
            section="ai",
        )
        self.sidebar.register_page(
            "preferences",
            "Settings",
            self.create_settings_page,
            icon_name="settings-color",
            tooltip="Application settings",
            pinned_bottom=True,
        )
        self.sidebar.show_page("welcome")
        self._refresh_theme_icons(
            self.theme_manager.get_theme(self.theme_manager.current_theme)
        )

    def create_welcome_page(self):
        page = JwWelcomePage(self)
        page.openModuleRequested.connect(self.sidebar.show_section)
        return page

    def create_pex_page(self):
        from vir.pv_rc.pex import JwPexPage

        return JwPexPage(ws=self.ws, parent=self)

    def create_schematic_page(self):
        return JwComingSoonPage("Schematic", "schematic-color", self)

    def create_layout_page(self):
        return JwComingSoonPage("Layout", "layout-color", self)

    def create_regression_page(self):
        return JwComingSoonPage("Regression", "regression-color", self)

    def create_simulation_page(self):
        return JwComingSoonPage("Simulation", "simulation-color", self)

    def create_signoff_page(self):
        return JwComingSoonPage("Signoff", "signoff-color", self)

    def create_import_page(self):
        return JwComingSoonPage("Import", "import-color", self)

    def create_export_page(self):
        return JwComingSoonPage("Export", "export-color", self)

    def create_settings_page(self):
        page = JwSettingsPage(
            self.theme_manager,
            self.theme_manager.current_theme,
            self.settings.path,
            self,
        )
        page.themeSelected.connect(self.apply_theme)
        return page

    def create_ai_chat_page(self):
        theme = self.theme_manager.get_theme(self.theme_manager.current_theme)
        page = JwAiChatPage(theme, self)
        page.sendRequested.connect(self._on_ai_request)
        self.chat_page = page
        return page

    def _on_ai_request(self, _text):
        if getattr(self, "chat_page", None) is not None:
            self.chat_page.append_message(
                "assistant",
                "AI backend is not connected yet. Connect a service to "
                "sendRequested to receive replies.",
            )

    def _refresh_theme_icons(self, theme):
        self.sidebar.navigation.refresh_icons(theme.nav_text)
        self.title_bar.refresh_icons(theme)
        if getattr(self, "chat_page", None) is not None:
            self.chat_page.refresh_icons(theme)

    def apply_theme(self, theme_name):
        theme = self.theme_manager.apply(theme_name)
        self.settings.set_theme(theme.name)
        self._refresh_theme_icons(theme)
        self.status_label.setText("Ready   |   Theme: %s" % theme.display_name)
        if self.sidebar.is_page_created("preferences"):
            self.sidebar.page_for_key("preferences").set_current_theme(theme.name)

    def show_theme_menu(self, anchor):
        menu = QMenu(self)
        for theme in self.theme_manager.themes():
            action = menu.addAction(theme.display_name)
            action.setCheckable(True)
            action.setChecked(theme.name == self.theme_manager.current_theme)
            action.triggered.connect(
                lambda _checked=False, name=theme.name: self.apply_theme(name)
            )
        menu.exec_(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            rect = self.rect()
            resize_area = QRect(
                rect.right() - self.resize_area_size,
                rect.bottom() - self.resize_area_size,
                self.resize_area_size,
                self.resize_area_size,
            )
            if hasattr(self, "resize_handle"):
                resize_handle_rect = self.resize_handle.rect()
                resize_handle_global_pos = self.resize_handle.mapToGlobal(
                    resize_handle_rect.topLeft()
                )
                resize_handle_global_rect = QRect(
                    resize_handle_global_pos.x(),
                    resize_handle_global_pos.y(),
                    resize_handle_rect.width(),
                    resize_handle_rect.height(),
                )
                if resize_handle_global_rect.contains(event.globalPos()):
                    self.resizing = True
                    self.resize_start_pos = event.globalPos()
                    self.resize_start_geometry = self.geometry()
                    event.accept()
                    return

            if resize_area.contains(event.pos()):
                self.resizing = True
                self.resize_start_pos = event.globalPos()
                self.resize_start_geometry = self.geometry()
                event.accept()

    def mouseMoveEvent(self, event):
        if self.resizing:
            delta = event.globalPos() - self.resize_start_pos
            new_width = max(400, self.resize_start_geometry.width() + delta.x())
            new_height = max(300, self.resize_start_geometry.height() + delta.y())
            self.setGeometry(
                self.resize_start_geometry.x(),
                self.resize_start_geometry.y(),
                new_width,
                new_height,
            )
            event.accept()
        else:
            rect = self.rect()
            resize_area = QRect(
                rect.right() - self.resize_area_size,
                rect.bottom() - self.resize_area_size,
                self.resize_area_size,
                self.resize_area_size,
            )
            if resize_area.contains(event.pos()):
                self.setCursor(Qt.SizeFDiagCursor)
            else:
                self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.resizing = False
            event.accept()

    def closeEvent(self, event):
        children = self.process_manager.running_children()
        bsub_jobs = self.process_manager.registered_bsub_jobs()
        has_background_work = bool(children or bsub_jobs)

        if has_background_work and not self._cleanup_started:
            process_lines = [
                "%s  (PID %d)" % (process.name, process.pid)
                for process in children[:8]
            ]
            if len(children) > 8:
                process_lines.append("... and %d more" % (len(children) - 8))
            if bsub_jobs:
                process_lines.append("LSF jobs: %s" % ", ".join(bsub_jobs))

            prompt = QMessageBox(self)
            prompt.setWindowTitle("Background work is still running")
            prompt.setIcon(QMessageBox.Warning)
            prompt.setText("Close Analog CAD and stop background work?")
            prompt.setInformativeText(
                "The following processes and registered LSF jobs will be "
                "terminated:\n\n%s" % "\n".join(process_lines)
            )
            cancel_button = prompt.addButton(QMessageBox.Cancel)
            close_button = prompt.addButton(
                "Close and Kill", QMessageBox.DestructiveRole
            )
            prompt.setDefaultButton(cancel_button)
            prompt.exec_()
            if prompt.clickedButton() is not close_button:
                event.ignore()
                return

        # 先让主界面消失并接受关闭，再在后台线程终止进程。
        self.hide()
        event.accept()
        if has_background_work and not self._cleanup_started:
            self._cleanup_started = True
            self.process_manager.terminate_async(children)

        try:
            if self.ws:
                self.ws.close()
        except Exception as e:
            print(f"Error closing skillbridge server: {e}")


def runGUI(ws=None):
    app = QApplication.instance()

    if app is None:
        app = QApplication(sys.argv)
        app.setStyle("Fusion")

        font = QFont("Microsoft YaHei", 9)
        app.setFont(font)

        window = JwAnalogCadApp(ws)
        window.show()

        sys.exit(app.exec_())
    else:
        print("Using existing QApplication instance, not starting a new event loop")

        window = JwAnalogCadApp(ws)
        window.show()

        return app


if __name__ == "__main__":
    # port = "lacaa_TV1_DBC_Virtuoso_jianwenl"
    port = None
    if port:
        from skillbridge import Workspace

        ws = Workspace.open(port)
        runGUI(ws=ws)
    else:
        runGUI()
