# -*- coding: utf-8 -*-
"""PEX (Post-layout Parasitic Extraction) 配置与运行页面。

页面只负责界面、配置收集与日志展示，全局风格由 JwThemeManager 提供的
应用级 QSS 统一控制，因此不包含任何独立主题或硬编码配色。
"""

import json
import os
import re
import threading

from PyQt5.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QFont, QTextCursor
from PyQt5.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

try:
    from func.pySkillApi import JwPySkillApi as JwAlsPySkillApi
except Exception:
    JwAlsPySkillApi = None

try:
    from vir.pv_rc.pexRunner import JwAlsRunPexTest
except ImportError:
    JwAlsRunPexTest = None

try:
    from func.alsLog import als_cad_log_record
except ImportError:
    als_cad_log_record = None


class JwPexPage(QWidget):
    """PEX 配置、运行与日志页面。"""

    pex_run_done = pyqtSignal(bool, str)
    pex_log_file_ready = pyqtSignal(str)
    pex_result_dirs_ready = pyqtSignal(list)

    _LVS_DEFINE_RE = re.compile(
        r'^\s*#DEFINE\s+(\w+)\s+(\S+)(?:\s*//\s*\{([^}]*)\})?'
    )
    _LVS_OPTION_EXCLUDED = {"RC_RUN", "RC_FLOW"}

    _README_TEXT = """PEX Extraction

本页面用于配置并提交版图寄生参数提取（PEX）任务。

Read Me
  1. 在 "Start Pex" 页填写项目信息与文件路径。
  2. 选择 LVS 规则文件后，页面会自动解析其中的 #DEFINE 选项。
  3. 指定 PEX 规则目录，页面会自动识别 CAPTAB / TABLE 中的 corner。
  4. 核对 Job 配置后点击 Run，任务日志会显示在 "Log" 页。

说明
  - LVS Rule、PEX Path 等路径既可以直接输入，也可以通过 Load 载入配置。
  - 运行前可先 Save，将当前参数保存为 JSON 配置，便于复用。
"""

    def __init__(self, ws=None, parent=None):
        super().__init__(parent)
        self.setObjectName("pex_page")

        self.ws = ws
        self.techLibList = ["35HDBC", "35HFS"]
        self.layerMapList = ["35HDBC.layermap", "35HFS.layermap", "gds.map"]
        self.user = os.environ.get("USER") or ""
        self.log_file = os.path.join(
            os.path.expanduser("~"), ".als_cad.log"
        )
        self.ex_tool = "gxrc"

        self._pex_running = False
        self._current_log_file = None
        self._log_pos = 0
        self._run_pex_job = None
        self._user_stopped = False
        self._current_result_dirs = []
        self._lvs_option_buttons = {}
        self._last_parsed_lvs_file = None
        self._suppress_cdl_gds_signal = False

        self.api = None
        self.lib_name = ""
        self.cell_name = ""
        self.view_name = ""
        self._load_current_cellview()

        self.init_ui()
        self._setup_run_ui_param()

        self.pex_run_done.connect(self._on_pex_run_done)
        self.pex_log_file_ready.connect(self._on_log_file_ready)
        self.pex_result_dirs_ready.connect(self._on_result_dirs_ready)

    # ------------------------------------------------------------------
    # 初始化
    # ------------------------------------------------------------------
    def _load_current_cellview(self):
        if JwAlsPySkillApi is None:
            return
        try:
            self.api = JwAlsPySkillApi(self.ws)
            cellview = self.api.geGetEditCellView()
            if cellview:
                self.lib_name = self.api.getSGq(cellview, "libName") or ""
                self.cell_name = self.api.getSGq(cellview, "cellName") or ""
                self.view_name = self.api.getSGq(cellview, "viewName") or ""
        except Exception:
            self.api = None

    def init_ui(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(12, 12, 12, 12)
        self.main_layout.setSpacing(10)

        self.tab_widget = QTabWidget()
        self.tab_widget.setObjectName("pexTabs")
        self.tab_widget.setDocumentMode(True)
        tab_bar = self.tab_widget.tabBar()
        tab_bar.setObjectName("pexTabBar")
        tab_bar.setCursor(Qt.PointingHandCursor)
        tab_bar.setElideMode(Qt.ElideNone)
        tab_bar.setExpanding(False)
        tab_bar.setUsesScrollButtons(False)
        tab_bar.setDrawBase(False)

        self.read_me_widget = QWidget()
        self.run_widget = QWidget()
        self.log_widget = QWidget()
        self.tab_widget.addTab(self.read_me_widget, "Read Me")
        self.tab_widget.addTab(self.run_widget, "Start Pex")
        self.tab_widget.addTab(self.log_widget, "Log")
        self.main_layout.addWidget(self.tab_widget)

        self._setup_readme_ui()
        self._setup_run_ui()
        self._setup_log_ui()

    def _setup_readme_ui(self):
        layout = QVBoxLayout(self.read_me_widget)
        layout.setContentsMargins(10, 10, 10, 10)
        readme = QTextEdit()
        readme.setObjectName("pexReadme")
        readme.setReadOnly(True)
        readme.setPlainText(self._README_TEXT)
        layout.addWidget(readme)

    # ------------------------------------------------------------------
    # Start Pex 页
    # ------------------------------------------------------------------
    def _setup_run_ui(self):
        main_layout = QVBoxLayout(self.run_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(8)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(8, 8, 8, 8)
        scroll_layout.setSpacing(10)

        scroll_layout.addWidget(self._build_project_group())
        scroll_layout.addWidget(self._build_file_group())
        scroll_layout.addWidget(self._build_lvs_file_group())
        scroll_layout.addWidget(self._build_lvs_option_group())
        scroll_layout.addWidget(self._build_pex_file_group())
        scroll_layout.addWidget(self._build_pex_option_group())
        scroll_layout.addWidget(self._build_job_group())
        scroll_layout.addStretch()

        self.scroll.setWidget(scroll_content)
        main_layout.addWidget(self.scroll, 1)

        button_layout = QHBoxLayout()
        button_layout.setSpacing(8)
        button_layout.setContentsMargins(0, 0, 15, 0)

        self.btn_load = QPushButton("Load")
        self.btn_load.setFixedWidth(100)
        self.btn_load.clicked.connect(self.load_config_callback)
        self.btn_save = QPushButton("Save")
        self.btn_save.setFixedWidth(100)
        self.btn_save.clicked.connect(self.save_config_callback)
        self.btn_run = QPushButton("Run")
        self.btn_run.setFixedWidth(100)
        self.btn_run.clicked.connect(self.run_callback)
        self._set_run_button_state("run")

        button_layout.addStretch()
        button_layout.addWidget(self.btn_load)
        button_layout.addWidget(self.btn_save)
        button_layout.addWidget(self.btn_run)
        main_layout.addLayout(button_layout)

    def _create_group(self, title):
        group = QGroupBox(title)
        group.setObjectName("pexGroup")
        group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        layout = QVBoxLayout(group)
        layout.setContentsMargins(4, 8, 4, 4)
        layout.setSpacing(10)
        return group, layout

    def _build_project_group(self):
        group, layout = self._create_group("Project Information")

        self.project_name_editor = QLineEdit()
        self.project_ver_editor = QLineEdit()
        self.platform_name_editor = QLineEdit()

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self._create_label("Project:", 130))
        row.addWidget(self.project_name_editor)
        row.addSpacing(30)
        row.addWidget(self._create_label("Version:", 50))
        row.addWidget(self.project_ver_editor)
        row.addSpacing(30)
        row.addWidget(self._create_label("Platform:", 50))
        row.addWidget(self.platform_name_editor)
        layout.addLayout(row)

        self.sch_lib_name_editor = QLineEdit()
        self.sch_lib_name_editor.setPlaceholderText("Schematic library")
        self.sch_cell_name_editor = QLineEdit()
        self.sch_cell_name_editor.setPlaceholderText("Schematic cell")
        self.sch_view_name_editor = QLineEdit("schematic")

        sch_row = QHBoxLayout()
        sch_row.setSpacing(6)
        sch_row.addWidget(self._create_label("Sch Lib:", 130))
        sch_row.addWidget(self.sch_lib_name_editor, 1)
        sch_row.addSpacing(20)
        sch_row.addWidget(self._create_label("Sch Cell:", 60))
        sch_row.addWidget(self.sch_cell_name_editor, 1)
        sch_row.addSpacing(20)
        sch_row.addWidget(self._create_label("Sch View:", 60))
        sch_row.addWidget(self.sch_view_name_editor, 1)
        layout.addLayout(sch_row)

        self.lay_lib_name_editor = QLineEdit()
        self.lay_lib_name_editor.setPlaceholderText("Layout library")
        self.lay_cell_name_editor = QLineEdit()
        self.lay_cell_name_editor.setPlaceholderText("Layout cell")
        self.lay_view_name_editor = QLineEdit("layout")

        lay_row = QHBoxLayout()
        lay_row.setSpacing(6)
        lay_row.addWidget(self._create_label("Lay Lib:", 130))
        lay_row.addWidget(self.lay_lib_name_editor, 1)
        lay_row.addSpacing(20)
        lay_row.addWidget(self._create_label("Lay Cell:", 60))
        lay_row.addWidget(self.lay_cell_name_editor, 1)
        lay_row.addSpacing(20)
        lay_row.addWidget(self._create_label("Lay View:", 60))
        lay_row.addWidget(self.lay_view_name_editor, 1)
        layout.addLayout(lay_row)

        self.cell_list_editor = QLineEdit()
        self.cell_list_editor.setPlaceholderText(
            "可选：cell list 文件路径。每行支持 2/3/6 列格式。留空则使用上方 Sch/Lay 行信息。"
        )
        self.cell_list_editor.textChanged.connect(self._on_cell_list_changed)
        layout.addLayout(
            self._create_layout_row("Cell List:", self.cell_list_editor)
        )

        self.cdl_path_editor = QLineEdit()
        self.cdl_path_editor.setPlaceholderText(
            "可选：CDL 文件路径，填写则 Sch Cell 使用该 CDL 不再导出。"
        )
        self.cdl_path_editor.textChanged.connect(self._on_cdl_gds_path_changed)
        layout.addLayout(
            self._create_layout_row("CDL Path:", self.cdl_path_editor)
        )

        self.gds_path_editor = QLineEdit()
        self.gds_path_editor.setPlaceholderText(
            "可选：GDS 文件路径，填写则 Lay Cell 使用该 GDS 不再导出。"
        )
        self.gds_path_editor.textChanged.connect(self._on_cdl_gds_path_changed)
        layout.addLayout(
            self._create_layout_row("GDS Path:", self.gds_path_editor)
        )

        self.work_dir_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Work Dir:", self.work_dir_editor)
        )
        self.save_dir_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Save Dir:", self.save_dir_editor)
        )
        return group

    def _build_file_group(self):
        group, layout = self._create_group("File Configuration")
        self.include_file_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Include File:", self.include_file_editor)
        )
        self.layer_map_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Layer Map:", self.layer_map_editor)
        )
        return group

    def _build_lvs_file_group(self):
        group, layout = self._create_group("LVS File")

        self.lvs_rule_editor = QLineEdit()
        self.lvs_rule_editor.textChanged.connect(self.lvs_path_changed_callback)

        lvs_rule_widget = QWidget()
        lvs_rule_widget.setObjectName("lvs_rule_widget")
        lvs_rule_layout = QHBoxLayout(lvs_rule_widget)
        lvs_rule_layout.setContentsMargins(0, 0, 0, 0)
        lvs_rule_layout.setSpacing(6)
        lvs_rule_layout.addWidget(self.lvs_rule_editor, 1)
        self.btn_open_lvs = QPushButton("Open")
        self.btn_open_lvs.setFixedWidth(80)
        self.btn_open_lvs.clicked.connect(self._open_lvs_file)
        lvs_rule_layout.addWidget(self.btn_open_lvs)
        layout.addLayout(self._create_layout_row("LVS Rule:", lvs_rule_widget))

        self.virtual_connect_group = QButtonGroup(self)
        virtual_widget = QWidget()
        virtual_widget.setObjectName("virtual_connect_widget")
        virtual_layout = QHBoxLayout(virtual_widget)
        virtual_layout.setContentsMargins(0, 0, 0, 0)
        virtual_layout.setSpacing(15)
        for mode in ("YES", "NO"):
            radio = QRadioButton(mode)
            if mode == "NO":
                radio.setChecked(True)
            radio.toggled.connect(self._on_virtual_connect_toggled)
            self.virtual_connect_group.addButton(radio)
            virtual_layout.addWidget(radio)

        virtual_layout.addSpacing(20)
        virtual_layout.addWidget(QLabel("Virtual Name:"))

        self.virtual_name_editor = QLineEdit()
        self.virtual_name_editor.setPlaceholderText(
            'options/可选项, 输入 ? 打开 lvs 文件里面开关 //VIRTUAL CONNECT NAME "?"'
        )
        virtual_layout.addWidget(self.virtual_name_editor, 1)
        layout.addLayout(
            self._create_layout_row("Virtual Connect:", virtual_widget)
        )
        self._on_virtual_connect_changed()

        self.text_depth_group = QButtonGroup(self)
        text_depth_widget = QWidget()
        text_depth_widget.setObjectName("text_depth_widget")
        text_depth_layout = QHBoxLayout(text_depth_widget)
        text_depth_layout.setContentsMargins(0, 0, 0, 0)
        text_depth_layout.setSpacing(15)
        for mode in ("None", "PRIMARY", "ALL"):
            radio = QRadioButton(mode)
            if mode == "None":
                radio.setChecked(True)
            self.text_depth_group.addButton(radio)
            text_depth_layout.addWidget(radio)

        hint = QLabel(
            "识别不到 pin 的情况 / short pin 的情况：PRIMARY(顶层 pin) | ALL(深层 pin)"
        )
        hint.setObjectName("hintLabel")
        text_depth_layout.addWidget(hint)
        text_depth_layout.addStretch()
        layout.addLayout(
            self._create_layout_row("Text Depth:", text_depth_widget)
        )
        return group

    def _build_lvs_option_group(self):
        group, layout = self._create_group(
            "LVS Options (不清楚如何设置 options，请先看 lvs 文件或者咨询 LVS 的同事)"
        )
        self.lvs_option_group = group

        self.lvs_option_scroll = QScrollArea()
        self.lvs_option_scroll.setWidgetResizable(True)
        self.lvs_option_scroll.setFrameShape(QFrame.NoFrame)
        self.lvs_option_scroll.setMinimumHeight(160)
        self.lvs_option_scroll.setMaximumHeight(280)
        self.lvs_option_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.lvs_option_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        self.lvs_option_content = QWidget()
        self.lvs_option_content.setObjectName("lvs_option_content")
        self.lvs_option_layout = QVBoxLayout(self.lvs_option_content)
        self.lvs_option_layout.setContentsMargins(6, 6, 6, 6)
        self.lvs_option_layout.setSpacing(6)
        self.lvs_option_scroll.setWidget(self.lvs_option_content)

        layout.addWidget(self.lvs_option_scroll)
        self._show_lvs_option_hint()
        return group

    def _build_pex_file_group(self):
        group, layout = self._create_group("PEX File")

        self.pex_path_editor = QLineEdit()
        self.pex_path_editor.textChanged.connect(self.pex_path_changed_callback)
        layout.addLayout(
            self._create_layout_row("PEX Path:", self.pex_path_editor)
        )

        self.query_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Query File:", self.query_editor)
        )
        self.cmd_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Cmd File:", self.cmd_editor)
        )
        self.mapping_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Mapping File:", self.mapping_editor)
        )
        self.pin_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Pin File:", self.pin_editor)
        )
        self.hcell_file_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Hcell File:", self.hcell_file_editor)
        )

        self.corner_list_widget = QWidget()
        self.corner_list_widget.setObjectName("corner_list_widget")
        self.corner_list_layout = QHBoxLayout(self.corner_list_widget)
        self.corner_list_layout.setContentsMargins(0, 0, 0, 0)
        self.corner_list_layout.setSpacing(15)
        self.corner_checkboxes = {}

        self.temperature_editor = QLineEdit()
        self.extract_cmd_editor = QLineEdit()
        return group

    def _build_pex_option_group(self):
        group, layout = self._create_group("PEX Option")

        layout.addLayout(
            self._create_layout_row("Corner Section:", self.corner_list_widget)
        )
        layout.addLayout(
            self._create_layout_row("Temperature:", self.temperature_editor)
        )
        layout.addLayout(
            self._create_layout_row("Extract Cmd:", self.extract_cmd_editor)
        )

        self.power_extract_group = QButtonGroup(self)
        power_widget = QWidget()
        power_widget.setObjectName("power_extract_widget")
        power_layout = QHBoxLayout(power_widget)
        power_layout.setContentsMargins(0, 0, 0, 0)
        power_layout.setSpacing(15)
        for mode in ("YES", "NO"):
            radio = QRadioButton(mode)
            if mode == "YES":
                radio.setChecked(True)
            self.power_extract_group.addButton(radio)
            power_layout.addWidget(radio)
        power_layout.addStretch()
        layout.addLayout(
            self._create_layout_row("Power Extract:", power_widget)
        )

        self.power_nets_editor = QLineEdit(
            "VSS SAVSS* *gnd* *GND* *VSS* *vss* VDD SAVDD* *VDD* "
            "*VCC* *vcc* *vdd* VPP VBB *VPP* *VBB*"
        )
        layout.addLayout(
            self._create_layout_row("Power Nets:", self.power_nets_editor)
        )

        self.extract_mode_group = QButtonGroup(self)
        extract_mode_widget = QWidget()
        extract_mode_widget.setObjectName("extract_mode_widget")
        extract_mode_layout = QHBoxLayout(extract_mode_widget)
        extract_mode_layout.setContentsMargins(0, 0, 0, 0)
        extract_mode_layout.setSpacing(15)
        for mode in ("RC",):
            radio = QRadioButton(mode)
            if mode == "RC":
                radio.setChecked(True)
            self.extract_mode_group.addButton(radio)
            extract_mode_layout.addWidget(radio)
        extract_mode_layout.addStretch()
        layout.addLayout(
            self._create_layout_row("Extract Mode:", extract_mode_widget)
        )

        self.couple_mode_group = QButtonGroup(self)
        couple_mode_widget = QWidget()
        couple_mode_widget.setObjectName("couple_mode_widget")
        couple_mode_layout = QHBoxLayout(couple_mode_widget)
        couple_mode_layout.setContentsMargins(0, 0, 0, 0)
        couple_mode_layout.setSpacing(15)
        for mode in ("NO", "YES"):
            radio = QRadioButton(mode)
            if mode == "NO":
                radio.setChecked(True)
            self.couple_mode_group.addButton(radio)
            couple_mode_layout.addWidget(radio)
        couple_mode_layout.addStretch()
        layout.addLayout(
            self._create_layout_row("Couple Mode:", couple_mode_widget)
        )

        self.couple_abs_threshold_editor = QLineEdit("1.00E-17")
        layout.addLayout(
            self._create_layout_row(
                "Couple Abs Threshold:", self.couple_abs_threshold_editor
            )
        )
        self.couple_rel_threshold_editor = QLineEdit("0.001")
        layout.addLayout(
            self._create_layout_row(
                "Couple Rel Threshold:", self.couple_rel_threshold_editor
            )
        )
        return group

    def _build_job_group(self):
        group, layout = self._create_group("Job & Tool Configuration")

        self.queue_editor = QLineEdit("pv_lacaa")
        self.max_jobs_editor = QLineEdit("60")

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self._create_label("Queue:", 130))
        row.addWidget(self.queue_editor)
        row.addSpacing(30)
        row.addWidget(self._create_label("Max Jobs:", 60))
        row.addWidget(self.max_jobs_editor)
        layout.addLayout(row)

        self.calibre_tool_editor = QLineEdit("module load ds/calibre/2023.3_14")
        layout.addLayout(
            self._create_layout_row("Calibre Tool:", self.calibre_tool_editor)
        )
        self.extract_tool_editor = QLineEdit()
        layout.addLayout(
            self._create_layout_row("Extract Tool:", self.extract_tool_editor)
        )
        return group

    # ------------------------------------------------------------------
    # Log 页
    # ------------------------------------------------------------------
    def _setup_log_ui(self):
        layout = QVBoxLayout(self.log_widget)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        toolbar = QHBoxLayout()
        self.auto_scroll_cb = QCheckBox("Auto scroll to bottom")
        self.auto_scroll_cb.setChecked(True)

        self.log_path_editor = QLineEdit()
        self.log_path_editor.setObjectName("logPathEditor")
        self.log_path_editor.setReadOnly(True)
        self.log_path_editor.setText("Not running")
        self.log_path_editor.setCursorPosition(0)
        self.log_path_editor.setMinimumWidth(200)
        self.log_path_editor.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        btn_clear = QPushButton("Clear")
        btn_clear.clicked.connect(lambda: self.log_view.clear())
        btn_open = QPushButton("Open Log File")
        btn_open.clicked.connect(self._open_log_file)
        btn_open_result = QPushButton("Open Result")
        btn_open_result.clicked.connect(self._open_result_dir)

        toolbar.addWidget(self.auto_scroll_cb)
        toolbar.addSpacing(20)
        toolbar.addWidget(QLabel("Log:"))
        toolbar.addWidget(self.log_path_editor, 1)
        toolbar.addWidget(btn_open_result)
        toolbar.addWidget(btn_open)
        toolbar.addWidget(btn_clear)
        layout.addLayout(toolbar)

        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("logView")
        self.log_view.setReadOnly(True)
        self.log_view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.log_view.setMaximumBlockCount(20000)
        mono = QFont("Monospace", 9)
        mono.setStyleHint(QFont.TypeWriter)
        self.log_view.setFont(mono)
        layout.addWidget(self.log_view, 1)

        self.log_timer = QTimer(self)
        self.log_timer.setInterval(500)
        self.log_timer.timeout.connect(self._refresh_log_view)

    # ------------------------------------------------------------------
    # 通用 UI 辅助
    # ------------------------------------------------------------------
    def _create_label(self, text, minimum_width=0):
        label = QLabel(text)
        if minimum_width:
            label.setMinimumWidth(minimum_width)
        return label

    def _create_layout_row(self, label_text, widget):
        layout = QHBoxLayout()
        layout.setSpacing(6)
        layout.addWidget(self._create_label(label_text, 130))
        layout.addWidget(widget, 1)
        return layout

    def _set_run_button_state(self, state):
        object_name = {
            "run": "primaryBtn",
            "stop": "dangerBtn",
            "stopping": "",
        }.get(state, "")
        self.btn_run.setObjectName(object_name)
        self.btn_run.style().unpolish(self.btn_run)
        self.btn_run.style().polish(self.btn_run)

    def _set_hint(self, label):
        label.setObjectName("hintLabel")
        label.setWordWrap(True)

    def _show_lvs_option_hint(self):
        hint = QLabel(
            "加载 LVS 文件后自动获取 options。\n"
            "DNW_pin / NW_pin / PW_pin 丢失（不建议在 well 上打 pin）时，"
            "可设置 #DEFINE ENABLE_WELL_TEXT TRUE。"
        )
        self._set_hint(hint)
        self.lvs_option_layout.addWidget(hint)
        self.lvs_option_layout.addStretch()

    # ------------------------------------------------------------------
    # 日志
    # ------------------------------------------------------------------
    def _log_user_action(self, action):
        if als_cad_log_record is None:
            return
        try:
            als_cad_log_record(self.log_file, action)
        except Exception:
            pass

    def _open_path(self, path):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            QMessageBox.warning(
                self, "Warning", "Cannot open path:\n%s" % path
            )

    def _on_log_file_ready(self, path):
        self._current_log_file = path
        self._log_pos = 0
        self.log_view.clear()
        self.log_path_editor.setText(path)
        self.log_path_editor.setToolTip(path)
        self.log_path_editor.setCursorPosition(0)
        self.tab_widget.setCurrentWidget(self.log_widget)
        self.log_timer.start()

    def _on_result_dirs_ready(self, dirs):
        self._current_result_dirs = [
            path for path in (dirs or []) if os.path.isdir(path)
        ]

    def _refresh_log_view(self):
        path = self._current_log_file
        if not path or not os.path.isfile(path):
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                handle.seek(self._log_pos)
                new_data = handle.read()
                self._log_pos = handle.tell()
        except Exception:
            return
        if not new_data:
            return
        scrollbar = self.log_view.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum() - 4
        self.log_view.moveCursor(QTextCursor.End)
        self.log_view.insertPlainText(new_data)
        self.log_view.moveCursor(QTextCursor.End)
        if self.auto_scroll_cb.isChecked() or at_bottom:
            scrollbar.setValue(scrollbar.maximum())

    def _open_log_file(self):
        path = self._current_log_file
        if not path or not os.path.isfile(path):
            QMessageBox.information(
                self, "Info", "Log file has not been generated yet."
            )
            return
        self._open_path(path)

    def _open_result_dir(self):
        dirs = [path for path in self._current_result_dirs if os.path.isdir(path)]
        if not dirs and self._run_pex_job is not None:
            dirs = [
                path
                for path in getattr(self._run_pex_job, "result_dirs", [])
                if os.path.isdir(path)
            ]
        if not dirs:
            QMessageBox.information(
                self, "Info", "Result directory has not been generated yet."
            )
            return
        self._open_path(dirs[0])

    def _open_lvs_file(self):
        path = (self.lvs_rule_editor.text() or "").strip()
        if not path or not os.path.isfile(path):
            QMessageBox.information(self, "Info", "LVS file not found.")
            return
        self._open_path(path)

    # ------------------------------------------------------------------
    # LVS 选项联动
    # ------------------------------------------------------------------
    def _on_virtual_connect_toggled(self, checked):
        if checked:
            self._on_virtual_connect_changed()

    def _on_virtual_connect_changed(self):
        button = self.virtual_connect_group.checkedButton()
        if button is None:
            return
        if button.text().upper() == "YES":
            self.virtual_name_editor.setReadOnly(False)
            if not self.virtual_name_editor.text().strip():
                self.virtual_name_editor.setText("?")
        else:
            self.virtual_name_editor.setReadOnly(True)

    def _on_cell_list_changed(self, text):
        if self._suppress_cdl_gds_signal:
            return
        if not (text or "").strip():
            return
        self._suppress_cdl_gds_signal = True
        try:
            self._clear_without_signal(self.cdl_path_editor)
            self._clear_without_signal(self.gds_path_editor)
        finally:
            self._suppress_cdl_gds_signal = False

    def _on_cdl_gds_path_changed(self, text):
        if self._suppress_cdl_gds_signal:
            return
        if not (text or "").strip():
            return
        self._suppress_cdl_gds_signal = True
        try:
            self._clear_without_signal(self.cell_list_editor)
        finally:
            self._suppress_cdl_gds_signal = False

    def _clear_without_signal(self, editor):
        if not editor.text():
            return
        editor.blockSignals(True)
        editor.clear()
        editor.blockSignals(False)

    def parse_lvs_defines(self, lvs_file):
        result = {}
        if not lvs_file or not os.path.isfile(lvs_file):
            return result
        try:
            with open(lvs_file, "r", encoding="latin-1", errors="replace") as handle:
                for line in handle:
                    match = self._LVS_DEFINE_RE.match(line)
                    if not match:
                        continue
                    name = match.group(1)
                    value = match.group(2)
                    choices_str = match.group(3)
                    if choices_str:
                        choices = [
                            choice.strip()
                            for choice in choices_str.split("/")
                            if choice.strip()
                        ]
                    else:
                        choices = []
                    if not choices:
                        choices = [value]
                    seen = set()
                    choices = [
                        choice
                        for choice in choices
                        if not (choice in seen or seen.add(choice))
                    ]
                    result[name] = {"value": value, "choices": choices}
        except Exception as exc:
            print("[WARN] Failed to parse LVS defines: %s" % exc)
        return result

    def parse_text_depth_from_lvs(self, lvs_file):
        if not lvs_file or not os.path.isfile(lvs_file):
            return "None"
        has_primary = False
        has_all = False
        try:
            with open(lvs_file, "r", encoding="latin-1", errors="replace") as handle:
                for line in handle:
                    if line.lstrip().startswith("//"):
                        continue
                    line_no_comment = re.sub(r"//.*$", "", line)
                    match = re.match(
                        r"^\s*TEXT\s+DEPTH\s+(\S+)",
                        line_no_comment,
                        re.IGNORECASE,
                    )
                    if match:
                        value = match.group(1).strip().upper()
                        if value == "ALL":
                            has_all = True
                        elif value == "PRIMARY":
                            has_primary = True
                    match = re.match(
                        r"^\s*PORT\s+DEPTH\s+(\S+)",
                        line_no_comment,
                        re.IGNORECASE,
                    )
                    if match and match.group(1).strip().upper() == "ALL":
                        has_all = True
        except Exception as exc:
            print("[WARN] Failed to parse TEXT DEPTH from LVS: %s" % exc)
        if has_all:
            return "ALL"
        if has_primary:
            return "PRIMARY"
        return "None"

    def _clear_lvs_option_ui(self):
        if not hasattr(self, "lvs_option_layout"):
            return
        self._lvs_option_buttons.clear()
        while self.lvs_option_layout.count():
            item = self.lvs_option_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def build_lvs_option_ui(self, options):
        if not hasattr(self, "lvs_option_layout"):
            return
        self._clear_lvs_option_ui()

        filtered = {}
        for name, info in (options or {}).items():
            if str(name).upper() in self._LVS_OPTION_EXCLUDED:
                continue
            filtered[name] = info

        if not filtered:
            self._show_lvs_option_hint()
            return

        grid_widget = QWidget()
        grid_widget.setObjectName("lvs_option_grid")
        grid = QGridLayout(grid_widget)
        grid.setContentsMargins(4, 4, 4, 4)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(10)

        for row, (name, info) in enumerate(filtered.items()):
            label = QLabel("%d. %s:" % (row + 1, name))
            label.setFixedWidth(260)
            label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            grid.addWidget(label, row, 0)

            group = QButtonGroup(self)
            current = (info.get("value") or "").strip().upper()
            original = info.get("value")

            for column, choice in enumerate(info.get("choices", []), start=1):
                wrapper = QWidget()
                wrapper.setObjectName("lvs_option_rb_wrapper")
                wrapper.setFixedWidth(150)
                wrapper_layout = QHBoxLayout(wrapper)
                wrapper_layout.setContentsMargins(0, 0, 0, 0)
                wrapper_layout.setSpacing(0)
                wrapper_layout.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

                radio = QRadioButton(choice)
                if choice.strip().upper() == current:
                    radio.setChecked(True)
                wrapper_layout.addWidget(radio)
                wrapper_layout.addStretch()

                grid.addWidget(
                    wrapper, row, column, Qt.AlignLeft | Qt.AlignVCenter
                )
                group.addButton(radio)

            self._lvs_option_buttons[name] = {
                "group": group,
                "value": original,
                "orig_value": original,
            }

        grid.setColumnStretch(0, 0)
        for column in range(1, 20):
            grid.setColumnStretch(column, 1)

        self.lvs_option_layout.addWidget(grid_widget)
        self.lvs_option_layout.addStretch()

    def get_lvs_options(self):
        result = {}
        for name, info in self._lvs_option_buttons.items():
            button = info["group"].checkedButton()
            if button is not None:
                result[name] = button.text()
            elif info.get("value"):
                result[name] = info["value"]
        return result

    # ------------------------------------------------------------------
    # 参数初始化
    # ------------------------------------------------------------------
    def _shell_env(self, name):
        if self.ws is not None:
            try:
                value = self.ws["getShellEnvVar"](name)
                if value:
                    return value
            except Exception:
                pass
        return os.getenv(name) or ""

    def _working_dir(self):
        if self.ws is not None:
            try:
                work_dir = self.ws["getWorkingDir"]()
                if work_dir:
                    return work_dir
            except Exception:
                pass
        return os.getcwd()

    def _setup_run_ui_param(self):
        project = self._shell_env("PROJ_NAME")
        version = self._shell_env("Ver")

        self.project_name_editor.setText(project)
        self.project_name_editor.setReadOnly(True)
        self.project_ver_editor.setText(version)
        self.project_ver_editor.setReadOnly(True)
        self.platform_name_editor.setText(
            "virtuoso" if self.ws is not None else "aether"
        )
        self.platform_name_editor.setReadOnly(True)

        work_dir = self._working_dir()
        if work_dir and os.path.isdir(work_dir):
            self.work_dir_editor.setText(work_dir)
            self.work_dir_editor.setReadOnly(True)

        if project and version:
            self.save_dir_editor.setText(
                "/proj/%s/%s/ver/pex_%s/%s"
                % (project, version, self.ex_tool, self.user)
            )

            libs_path = "/proj/%s/%s/libs" % (project, version)
            tech_lib = None
            for name in self.techLibList:
                candidate = os.path.join(libs_path, name)
                if os.path.exists(candidate):
                    tech_lib = candidate
                    break

            include_file = None
            if "DBC" in version:
                include_file = (
                    "/apps/imctf/cad/runset/%s/%s/current/"
                    "calibre_empty_subckt_DBC.sp"
                    % (project, version.lower())
                )
            elif "FS" in version:
                include_file = (
                    "/apps/imctf/cad/runset/%s/%s/current/"
                    "calibre_empty_subckt_FS.sp"
                    % (project, version.lower())
                )
            if include_file:
                self.include_file_editor.setText(include_file)

            if tech_lib:
                for layermap in self.layerMapList:
                    candidate = os.path.join(tech_lib, layermap)
                    if os.path.exists(candidate):
                        self.layer_map_editor.setText(candidate)
                        break

        self.sch_lib_name_editor.setText(self.lib_name)
        self.sch_cell_name_editor.setText(self.cell_name)
        self.lay_lib_name_editor.setText(self.lib_name)
        self.lay_cell_name_editor.setText(self.cell_name)

        current_view = (self.view_name or "").strip()
        lower_view = current_view.lower()
        if "lay" in lower_view:
            self.lay_view_name_editor.setText(current_view)
            self.sch_view_name_editor.setText("schematic")
        elif "sch" in lower_view:
            self.sch_view_name_editor.setText(current_view)
            self.lay_view_name_editor.setText("layout")
        else:
            self.sch_view_name_editor.setText("schematic")
            self.lay_view_name_editor.setText(current_view or "layout")

    # ------------------------------------------------------------------
    # PEX 路径联动
    # ------------------------------------------------------------------
    def pex_path_changed_callback(self):
        pex_path = self.pex_path_editor.text()
        if not pex_path or not os.path.exists(pex_path):
            return

        release_info = self.read_release_note_file(
            os.path.join(pex_path, "release.note")
        )
        lower_path = pex_path.lower()

        if "glory" in lower_path or "gxrc" in lower_path:
            self.extract_cmd_editor.setText("gxrc")
            self.save_dir_editor.setText(
                "/proj/%s/%s/ver/pex_gxrc/%s"
                % (
                    self.project_name_editor.text(),
                    self.project_ver_editor.text(),
                    self.user,
                )
            )
            version = self.check_glory_version(release_info["tool_version"])
            if version:
                self.extract_tool_editor.setText("module load glory/%s" % version)
        elif "rce" in lower_path:
            self.extract_cmd_editor.setText("empExtract")
            self.save_dir_editor.setText(
                "/proj/%s/%s/ver/pex_rce/%s"
                % (
                    self.project_name_editor.text(),
                    self.project_ver_editor.text(),
                    self.user,
                )
            )
            version = self.check_rce_version(release_info["tool_version"])
            if version:
                self.extract_tool_editor.setText(
                    "module load empyrean/rcexplore/%s" % version
                )

        cci_path = os.path.join(pex_path, "CCI_Flow_for_CUI")
        if os.path.isdir(cci_path):
            for file_name in os.listdir(cci_path):
                if file_name.startswith("."):
                    continue
                file_path = os.path.join(cci_path, file_name)
                if not os.path.isfile(file_path):
                    continue
                lower_name = file_name.lower()
                if "pin" in lower_name:
                    self.pin_editor.setText(file_path)
                elif "map" in lower_name:
                    self.mapping_editor.setText(file_path)
                elif "query" in lower_name:
                    self.query_editor.setText(file_path)
                elif "hcell" in lower_name:
                    self.hcell_file_editor.setText(file_path)
                elif "cmd" in lower_name:
                    self.cmd_editor.setText(file_path)

        cmd_file = self.cmd_editor.text()
        if cmd_file and os.path.exists(cmd_file):
            if "glory" in lower_path or "gxrc" in lower_path:
                cmd_info = self.read_glory_cmd_get_value(cmd_file)
                if cmd_info:
                    if cmd_info.get("MODE"):
                        self.set_couple_mode(cmd_info["MODE"])
                    if cmd_info.get("ABS_THRESHOLD"):
                        self.couple_abs_threshold_editor.setText(
                            cmd_info["ABS_THRESHOLD"]
                        )
                    if cmd_info.get("REL_THRESHOLD"):
                        self.couple_rel_threshold_editor.setText(
                            cmd_info["REL_THRESHOLD"]
                        )
                    self.set_couple_mode_readonly(True)
                    if cmd_info.get("EXT_POWER"):
                        self.set_power_mode(cmd_info["EXT_POWER"])
                    if cmd_info.get("EXT_MODE"):
                        self.set_extract_mode(cmd_info["EXT_MODE"])

        lvs_file = self.lvs_rule_editor.text()
        if lvs_file and os.path.isfile(lvs_file):
            lvs_name = os.path.basename(lvs_file)
            expected_lvs = release_info.get("lvs_version")
            if not expected_lvs:
                QMessageBox.information(
                    self,
                    "ERROR",
                    "release note is not find, release note file name must be release.note!",
                )
                return
            if lvs_name != expected_lvs:
                QMessageBox.information(
                    self, "ERROR", "lvs version and pex version is not match!"
                )
                return

        if "glory" in lower_path or "gxrc" in lower_path:
            captab_path = os.path.join(pex_path, "CAPTAB")
            if os.path.exists(captab_path):
                self.refresh_corner_checkboxes(captab_path)
            else:
                QMessageBox.information(
                    self, "ERROR", "%s is not existed!" % captab_path
                )
        elif "rce" in lower_path:
            table_path = os.path.join(pex_path, "TABLE")
            if os.path.exists(table_path):
                self.refresh_corner_checkboxes(table_path)
            else:
                QMessageBox.information(
                    self, "ERROR", "%s is not existed!" % table_path
                )

    def _corner_sort_key(self, name):
        first = (name or "").strip().upper()[:1]
        order = {"T": 0, "C": 1, "R": 2}
        return (order.get(first, 3), (name or "").strip().upper())

    def refresh_corner_checkboxes(self, table_path):
        self.clear_corner_checkboxes()
        if not os.path.isdir(table_path):
            return

        base_names = []
        for file_name in os.listdir(table_path):
            if file_name.startswith("."):
                continue
            if not file_name.lower().endswith((".captab", ".table")):
                continue
            dot_index = file_name.rfind(".")
            if dot_index > 0:
                base_names.append(file_name[:dot_index])

        if not base_names:
            return

        common_prefix = os.path.commonprefix(base_names)
        if common_prefix and not common_prefix.endswith("_"):
            underscore_index = common_prefix.rfind("_")
            if underscore_index >= 0:
                common_prefix = common_prefix[: underscore_index + 1]
            else:
                common_prefix = ""

        options = []
        for name in base_names:
            corner = name[len(common_prefix):] if common_prefix else name
            corner = corner.strip()
            if corner and corner not in options:
                options.append(corner)
        options.sort(key=self._corner_sort_key)

        for name in options:
            checkbox = QCheckBox(name)
            self.corner_checkboxes[name] = checkbox
            self.corner_list_layout.addWidget(checkbox)
        self.corner_list_layout.addStretch()

    def clear_corner_checkboxes(self):
        self.corner_checkboxes.clear()
        while self.corner_list_layout.count():
            item = self.corner_list_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()

    def get_corner_list(self):
        return ",".join(
            name for name, checkbox in self.corner_checkboxes.items()
            if checkbox.isChecked()
        )

    def lvs_path_changed_callback(self):
        lvs_file = (self.lvs_rule_editor.text() or "").strip()

        if not lvs_file or not os.path.isfile(lvs_file):
            if self._last_parsed_lvs_file is not None:
                self._last_parsed_lvs_file = None
                self.build_lvs_option_ui({})
            return

        if lvs_file != self._last_parsed_lvs_file:
            self._last_parsed_lvs_file = lvs_file
            self.build_lvs_option_ui(self.parse_lvs_defines(lvs_file))
            detected_depth = self.parse_text_depth_from_lvs(lvs_file)
            self.set_text_depth(detected_depth)
            print(
                "[INFO] Text Depth auto-detected from LVS: %s" % detected_depth,
                flush=True,
            )

        pex_path = self.pex_path_editor.text()
        if not pex_path or not os.path.exists(pex_path):
            return

        result = self.read_release_note_file(
            os.path.join(pex_path, "release.note")
        )
        expected_lvs = result.get("lvs_version")
        if not expected_lvs:
            QMessageBox.information(
                self,
                "ERROR",
                "release note is not find, release note file name must be release.note!",
            )
            return
        if os.path.basename(lvs_file) != expected_lvs:
            QMessageBox.information(
                self, "ERROR", "lvs version and pex version is not match!"
            )

    # ------------------------------------------------------------------
    # 模式读写
    # ------------------------------------------------------------------
    def get_extract_mode(self):
        button = self.extract_mode_group.checkedButton()
        return button.text() if button else None

    def get_power_extract(self):
        button = self.power_extract_group.checkedButton()
        return button.text() if button else None

    def get_couple_mode(self):
        button = self.couple_mode_group.checkedButton()
        return button.text() if button else None

    def get_virtual_connect(self):
        button = self.virtual_connect_group.checkedButton()
        return button.text() if button else "YES"

    def get_text_depth(self):
        button = self.text_depth_group.checkedButton()
        return button.text() if button else "None"

    def set_text_depth(self, mode):
        if not mode:
            return
        target = str(mode).strip().upper()
        for button in self.text_depth_group.buttons():
            if button.text().upper() == target:
                button.setChecked(True)
                return

    def set_couple_mode(self, mode):
        if not mode:
            return
        target = str(mode).upper()
        for button in self.couple_mode_group.buttons():
            if button.text().upper() == target:
                button.setChecked(True)
                return

    def set_couple_mode_readonly(self, readonly):
        for button in self.couple_mode_group.buttons():
            if readonly:
                button.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                button.setFocusPolicy(Qt.NoFocus)
            else:
                button.setAttribute(Qt.WA_TransparentForMouseEvents, False)
                button.setFocusPolicy(Qt.StrongFocus)
        self.couple_abs_threshold_editor.setReadOnly(readonly)
        self.couple_rel_threshold_editor.setReadOnly(readonly)

    def set_extract_mode(self, mode):
        if not mode:
            return
        target = str(mode).upper()
        for button in self.extract_mode_group.buttons():
            if button.text().upper() == target:
                button.setChecked(True)
                return

    def set_power_mode(self, mode):
        if not mode:
            return
        target = str(mode).upper()
        for button in self.power_extract_group.buttons():
            if button.text().upper() == target:
                button.setChecked(True)
                return

    def set_virtual_connect(self, mode):
        if not mode:
            return
        target = str(mode).upper()
        for button in self.virtual_connect_group.buttons():
            if button.text().upper() == target:
                if not button.isChecked():
                    button.setChecked(True)
                else:
                    self._on_virtual_connect_changed()
                return

    # ------------------------------------------------------------------
    # 规则文件解析
    # ------------------------------------------------------------------
    def read_glory_cmd_get_value(self, cmd_file):
        result = {}
        with open(cmd_file, "r", encoding="latin-1", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                if line.startswith("COUPLE_TO_GROUND"):
                    inner = line[len("COUPLE_TO_GROUND{"):].rstrip("}").strip()
                    parts = inner.split()
                    if len(parts) >= 2:
                        result[parts[0]] = parts[1]
                elif line.startswith("EXT_POWER"):
                    parts = line.split()
                    if len(parts) > 1:
                        result["EXT_POWER"] = parts[1]
                elif line.startswith("PG_NETS"):
                    parts = line.split()
                    if len(parts) > 1:
                        result["PG_NETS"] = " ".join(parts[1:])
                elif line.startswith("EXT_MODE"):
                    parts = line.split()
                    if len(parts) > 1:
                        result["EXT_MODE"] = parts[1]
        return result

    def read_corner_file(self, corner_file):
        corner_names = []
        corner_version_path = []
        if not corner_file or not os.path.isfile(corner_file):
            return corner_names, corner_version_path
        with open(
            corner_file, "r", encoding="latin-1", errors="replace"
        ) as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                parts = line.split(None, 1)
                if len(parts) < 2:
                    continue
                key, value = parts[0].upper(), parts[1].strip()
                if key == "CORNER_NAME":
                    if value not in corner_names:
                        corner_names.append(value)
                elif key == "CAPTAB":
                    dir_path = os.path.dirname(value)
                    if dir_path and dir_path not in corner_version_path:
                        corner_version_path.append(dir_path)
        return corner_names, corner_version_path

    def read_release_note_file(self, release_note):
        result = {"lvs_version": None, "tool_version": None}
        if not release_note or not os.path.isfile(release_note):
            return result
        with open(
            release_note, "r", encoding="latin-1", errors="replace"
        ) as handle:
            for line in handle:
                line = line.strip()
                if ":" not in line:
                    continue
                normalized = line.replace("*", "").replace(" ", "")
                if normalized.lower().startswith("lvs"):
                    value = normalized.split(":", 1)[1]
                    if value.lower().endswith(".lvs"):
                        result["lvs_version"] = value
                elif (
                    normalized.lower().startswith("glory")
                    or normalized.lower().startswith("rce")
                ):
                    value = normalized.split(":", 1)[1]
                    if "rce" in value.lower() or "glory" in value.lower():
                        result["tool_version"] = value
                if result["lvs_version"] and result["tool_version"]:
                    break
        return result

    def check_glory_version(self, release_note_version):
        return self._match_module_version(
            "/apps/cad/modulefiles/tools/glory", release_note_version
        )

    def check_rce_version(self, release_note_version):
        return self._match_module_version(
            "/apps/cad/modulefiles/tools/empyrean/rcexplore",
            release_note_version,
        )

    def _match_module_version(self, module_dir, release_note_version):
        if not release_note_version or not os.path.isdir(module_dir):
            return None
        version_lower = release_note_version.lower()
        for file_name in os.listdir(module_dir):
            if file_name.startswith("."):
                continue
            if os.path.isfile(os.path.join(module_dir, file_name)):
                if file_name.lower() in version_lower:
                    return file_name
        return None

    # ------------------------------------------------------------------
    # 配置保存 / 加载
    # ------------------------------------------------------------------
    def save_config(self):
        sch_lib = (self.sch_lib_name_editor.text() or "").strip()
        sch_cell = (self.sch_cell_name_editor.text() or "").strip()
        lay_lib = (self.lay_lib_name_editor.text() or "").strip()
        lay_cell = (self.lay_cell_name_editor.text() or "").strip()

        config_data = self._collect_config()

        cdl_path = (self.cdl_path_editor.text() or "").strip()
        gds_path = (self.gds_path_editor.text() or "").strip()

        if cdl_path and not os.path.isfile(cdl_path):
            QMessageBox.critical(
                self, "Error", "CDL Path file not found:\n%s" % cdl_path
            )
            return None
        if gds_path and not os.path.isfile(gds_path):
            QMessageBox.critical(
                self, "Error", "GDS Path file not found:\n%s" % gds_path
            )
            return None

        if cdl_path:
            cdl_name = os.path.splitext(os.path.basename(cdl_path))[0]
            if not sch_cell:
                sch_cell = cdl_name
                config_data["Sch Cell"] = sch_cell
        if gds_path:
            gds_name = os.path.splitext(os.path.basename(gds_path))[0]
            if not lay_cell:
                lay_cell = gds_name
                config_data["Lay Cell"] = lay_cell
        if cdl_path and gds_path:
            cdl_name = os.path.splitext(os.path.basename(cdl_path))[0]
            gds_name = os.path.splitext(os.path.basename(gds_path))[0]
            if cdl_name != gds_name:
                QMessageBox.critical(
                    self,
                    "Error",
                    "CDL and GDS file names must be identical when both provided.\n\n"
                    "CDL: %s\nGDS: %s" % (cdl_name, gds_name),
                )
                return None

        optional_fields = {
            "Virtual Name", "LVS Options", "CDL Path", "GDS Path",
            "Cell List", "Sch Lib", "Sch Cell", "Lay Lib", "Lay Cell",
        }
        empty_fields = []
        for key, value in config_data.items():
            if key in optional_fields:
                continue
            if value is None or (isinstance(value, str) and not value.strip()):
                empty_fields.append(key)
            elif not isinstance(value, str) and not str(value).strip():
                empty_fields.append(key)
        if empty_fields:
            QMessageBox.critical(
                self,
                "Error",
                "The following fields cannot be empty:\n%s"
                % "\n".join(empty_fields),
            )
            return None

        if not config_data["Cell List"].strip():
            if not (sch_lib and sch_cell and lay_lib and lay_cell):
                QMessageBox.critical(
                    self,
                    "Error",
                    "Cell List is empty, and Sch/Lay Lib/Cell must all be filled.",
                )
                return None

        work_dir = self.work_dir_editor.text()
        if not os.path.isdir(work_dir):
            QMessageBox.critical(
                self, "Error", "Invalid or non-existent Work Dir:\n%s" % work_dir
            )
            return None

        file_path = os.path.join(
            work_dir, "%s_pex_config.json" % config_data["Project"]
        )
        try:
            with open(file_path, "w", encoding="utf-8") as handle:
                json.dump(config_data, handle, indent=4, ensure_ascii=False)
        except Exception as exc:
            QMessageBox.critical(
                self, "Error", "Failed to save config:\n%s" % exc
            )
            return None
        return file_path

    def _collect_config(self):
        return {
            "Project": self.project_name_editor.text(),
            "Version": self.project_ver_editor.text(),
            "Platform": self.platform_name_editor.text(),
            "Sch Lib": self.sch_lib_name_editor.text(),
            "Sch Cell": self.sch_cell_name_editor.text(),
            "Sch View": self.sch_view_name_editor.text(),
            "Lay Lib": self.lay_lib_name_editor.text(),
            "Lay Cell": self.lay_cell_name_editor.text(),
            "Lay View": self.lay_view_name_editor.text(),
            "Cell List": self.cell_list_editor.text(),
            "CDL Path": self.cdl_path_editor.text(),
            "GDS Path": self.gds_path_editor.text(),
            "Work Dir": self.work_dir_editor.text(),
            "Save Dir": self.save_dir_editor.text(),
            "Include File": self.include_file_editor.text(),
            "Layer Map": self.layer_map_editor.text(),
            "LVS Rule": self.lvs_rule_editor.text(),
            "Virtual Connect": self.get_virtual_connect(),
            "Virtual Name": self.virtual_name_editor.text(),
            "Text Depth": self.get_text_depth(),
            "LVS Options": self.get_lvs_options(),
            "PEX Path": self.pex_path_editor.text(),
            "Query File": self.query_editor.text(),
            "Cmd File": self.cmd_editor.text(),
            "Mapping File": self.mapping_editor.text(),
            "Pin File": self.pin_editor.text(),
            "Hcell File": self.hcell_file_editor.text(),
            "Corner List": self.get_corner_list(),
            "Temperature": self.temperature_editor.text(),
            "Extract Cmd": self.extract_cmd_editor.text(),
            "Power Extract": self.get_power_extract(),
            "Power Nets": self.power_nets_editor.text(),
            "Extract Mode": self.get_extract_mode(),
            "Couple Mode": self.get_couple_mode(),
            "Couple Abs Threshold": self.couple_abs_threshold_editor.text(),
            "Couple Rel Threshold": self.couple_rel_threshold_editor.text(),
            "Queue": self.queue_editor.text(),
            "Max Jobs": self.max_jobs_editor.text(),
            "Calibre Tool": self.calibre_tool_editor.text(),
            "Extract Tool": self.extract_tool_editor.text(),
        }

    def _apply_config_to_ui(self, cfg):
        if not isinstance(cfg, dict):
            raise ValueError("Configuration content must be a JSON object.")

        field_map = [
            ("Project", self.project_name_editor),
            ("Version", self.project_ver_editor),
            ("Platform", self.platform_name_editor),
            ("Sch Lib", self.sch_lib_name_editor),
            ("Sch Cell", self.sch_cell_name_editor),
            ("Sch View", self.sch_view_name_editor),
            ("Lay Lib", self.lay_lib_name_editor),
            ("Lay Cell", self.lay_cell_name_editor),
            ("Lay View", self.lay_view_name_editor),
            ("Cell List", self.cell_list_editor),
            ("CDL Path", self.cdl_path_editor),
            ("GDS Path", self.gds_path_editor),
            ("Work Dir", self.work_dir_editor),
            ("Save Dir", self.save_dir_editor),
            ("Include File", self.include_file_editor),
            ("Layer Map", self.layer_map_editor),
            ("LVS Rule", self.lvs_rule_editor),
            ("Virtual Name", self.virtual_name_editor),
            ("PEX Path", self.pex_path_editor),
            ("Query File", self.query_editor),
            ("Cmd File", self.cmd_editor),
            ("Mapping File", self.mapping_editor),
            ("Pin File", self.pin_editor),
            ("Hcell File", self.hcell_file_editor),
            ("Temperature", self.temperature_editor),
            ("Extract Cmd", self.extract_cmd_editor),
            ("Power Nets", self.power_nets_editor),
            ("Couple Abs Threshold", self.couple_abs_threshold_editor),
            ("Couple Rel Threshold", self.couple_rel_threshold_editor),
            ("Queue", self.queue_editor),
            ("Max Jobs", self.max_jobs_editor),
            ("Calibre Tool", self.calibre_tool_editor),
            ("Extract Tool", self.extract_tool_editor),
        ]

        editors = [
            self.pex_path_editor,
            self.lvs_rule_editor,
            self.cell_list_editor,
            self.cdl_path_editor,
            self.gds_path_editor,
        ]
        for editor in editors:
            editor.blockSignals(True)
        self._suppress_cdl_gds_signal = True
        try:
            for key, editor in field_map:
                if key in cfg and cfg[key] is not None:
                    editor.setText(str(cfg[key]))
            old_lib = cfg.get("Lib")
            if old_lib:
                if "Sch Lib" not in cfg:
                    self.sch_lib_name_editor.setText(str(old_lib))
                if "Lay Lib" not in cfg:
                    self.lay_lib_name_editor.setText(str(old_lib))
            old_cell = cfg.get("Cell")
            if old_cell:
                if "Sch Cell" not in cfg:
                    self.sch_cell_name_editor.setText(str(old_cell))
                if "Lay Cell" not in cfg:
                    self.lay_cell_name_editor.setText(str(old_cell))
            if (
                "Sch View" not in cfg
                and "Lay View" not in cfg
                and cfg.get("View")
            ):
                old_view = str(cfg["View"]).strip()
                if "lay" in old_view.lower():
                    self.lay_view_name_editor.setText(old_view)
                elif "sch" in old_view.lower():
                    self.sch_view_name_editor.setText(old_view)
        finally:
            self._suppress_cdl_gds_signal = False
            for editor in editors:
                editor.blockSignals(False)

        if "Virtual Connect" in cfg:
            self.set_virtual_connect(cfg["Virtual Connect"])
        if "Text Depth" in cfg:
            self.set_text_depth(cfg["Text Depth"])
        if "Power Extract" in cfg:
            self.set_power_mode(cfg["Power Extract"])
        if "Extract Mode" in cfg:
            self.set_extract_mode(cfg["Extract Mode"])
        if "Couple Mode" in cfg:
            self.set_couple_mode(cfg["Couple Mode"])

        pex_path = self.pex_path_editor.text().strip()
        if pex_path and os.path.isdir(pex_path):
            lower = pex_path.lower()
            if "glory" in lower or "gxrc" in lower:
                table_path = os.path.join(pex_path, "CAPTAB")
            elif "rce" in lower:
                table_path = os.path.join(pex_path, "TABLE")
            else:
                table_path = None
            if table_path and os.path.isdir(table_path):
                self.refresh_corner_checkboxes(table_path)

        corner_list = cfg.get("Corner List", "")
        if isinstance(corner_list, str):
            wanted = {
                name.strip()
                for name in corner_list.replace(",", " ").split()
                if name.strip()
            }
            for name, checkbox in self.corner_checkboxes.items():
                checkbox.setChecked(name in wanted)

        lvs_file = self.lvs_rule_editor.text().strip()
        if lvs_file and os.path.isfile(lvs_file):
            self._last_parsed_lvs_file = lvs_file
            self.build_lvs_option_ui(self.parse_lvs_defines(lvs_file))
        else:
            self._last_parsed_lvs_file = None
            self.build_lvs_option_ui({})

        saved_options = cfg.get("LVS Options", {})
        if isinstance(saved_options, dict):
            for name, value in saved_options.items():
                info = self._lvs_option_buttons.get(name)
                if not info:
                    continue
                for button in info["group"].buttons():
                    if button.text() == value:
                        button.setChecked(True)
                        break

    def save_config_callback(self):
        work_dir = self.work_dir_editor.text().strip()
        default_dir = work_dir if os.path.isdir(work_dir) else os.path.expanduser("~")
        default_name = "%s_pex_config.json" % (
            self.project_name_editor.text().strip() or "pex"
        )
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Configuration",
            os.path.join(default_dir, default_name),
            "JSON Files (*.json);;All Files (*)",
        )
        if not file_path:
            return
        if not file_path.lower().endswith(".json"):
            file_path += ".json"

        try:
            with open(file_path, "w", encoding="utf-8") as handle:
                json.dump(self._collect_config(), handle, indent=4, ensure_ascii=False)
        except Exception as exc:
            QMessageBox.critical(
                self, "Error", "Failed to save configuration:\n%s" % exc
            )
            return
        QMessageBox.information(
            self, "Save Configuration", "Configuration saved to:\n%s" % file_path
        )

    def load_config_callback(self):
        work_dir = self.work_dir_editor.text().strip()
        default_dir = work_dir if os.path.isdir(work_dir) else os.path.expanduser("~")
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Load Configuration",
            default_dir,
            "JSON Files (*.json);;All Files (*)",
        )
        if not file_path:
            return

        try:
            with open(file_path, "r", encoding="utf-8") as handle:
                cfg = json.load(handle)
        except Exception as exc:
            QMessageBox.critical(
                self, "Error", "Failed to load configuration:\n%s" % exc
            )
            return

        try:
            self._apply_config_to_ui(cfg)
        except Exception as exc:
            QMessageBox.critical(
                self, "Error", "Failed to apply configuration:\n%s" % exc
            )
            return

        QMessageBox.information(
            self, "Load Configuration", "Configuration loaded from:\n%s" % file_path
        )

    # ------------------------------------------------------------------
    # 运行 / 停止
    # ------------------------------------------------------------------
    def run_callback(self):
        if self._pex_running:
            self._stop_pex()
            return

        if JwAlsRunPexTest is None:
            QMessageBox.warning(
                self,
                "PEX Runner",
                "PEX 作业运行器未配置。请接入 JwAlsRunPexTest 后再提交任务。",
            )
            return

        self._log_user_action("PEX_T")
        config = self.save_config()
        if not config:
            return

        self._pex_running = True
        self._user_stopped = False
        self.btn_run.setText("Stop")
        self._set_run_button_state("stop")
        self._current_log_file = None
        self._log_pos = 0
        self._current_result_dirs = []
        self.log_view.clear()
        self.log_path_editor.setText("Initializing ...")
        self.log_path_editor.setCursorPosition(0)
        self.tab_widget.setCurrentWidget(self.log_widget)

        def _worker(config_file):
            ok = True
            message = ""
            try:
                run_job = JwAlsRunPexTest(config_file=config_file)
                self._run_pex_job = run_job
                try:
                    self.pex_log_file_ready.emit(run_job.log_file)
                except Exception:
                    pass
                run_job.batch_run()
            except Exception as exc:
                import traceback

                ok = False
                message = "%s\n%s" % (exc, traceback.format_exc())
                print("[ERROR] PEX run failed: %s" % exc, flush=True)
            finally:
                try:
                    self.pex_result_dirs_ready.emit(
                        list(getattr(self._run_pex_job, "result_dirs", []) or [])
                    )
                except Exception:
                    pass
                self.pex_run_done.emit(ok, message)

        threading.Thread(
            target=_worker,
            args=(config,),
            daemon=True,
            name="PEX-Worker",
        ).start()

    def _stop_pex(self):
        if not self._pex_running or self._user_stopped:
            return
        self._user_stopped = True
        self.btn_run.setEnabled(False)
        self.btn_run.setText("Stopping ...")
        self._set_run_button_state("stopping")

        job = self._run_pex_job
        if job is None:
            return

        def _do_stop():
            try:
                job.stop()
            except Exception as exc:
                print("[WARN] stop error: %s" % exc, flush=True)

        threading.Thread(
            target=_do_stop, daemon=True, name="PEX-Stop"
        ).start()

    def _on_pex_run_done(self, ok, message):
        self._refresh_log_view()
        self.log_timer.stop()
        self._pex_running = False
        self.btn_run.setEnabled(True)
        self.btn_run.setText("Run")
        self._set_run_button_state("run")

        stopped_by_user = self._user_stopped
        self._user_stopped = False
        self._run_pex_job = None

        if stopped_by_user:
            QMessageBox.information(
                self,
                "PEX Stopped",
                "PEX task has been stopped. Related jobs have been killed.",
            )
            return
        if not ok:
            QMessageBox.critical(
                self,
                "PEX Error",
                "PEX task failed. Please check the 'Log' tab:\n\n%s"
                % (message[-1000:] if message else "unknown error"),
            )
            return
        QMessageBox.information(
            self,
            "PEX Done",
            "PEX task finished. Please check the 'Log' tab.",
        )
