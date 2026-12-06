# -*- coding: utf-8 -*-
"""作业监控：批次色块网格 + 流程式阶段进度。

监控层是只读观察者：
- ``JwJobStatusSource`` 用 QTimer 增量读取 PEX 日志并正则解析，或接收外部
  逐作业回调，所有结果只通过信号送到主线程，不在工作线程操作 QWidget；
- ``JwJobModel`` / ``JwJobTileView`` / ``JwStageMonitor`` / 详情面板全部在
  主线程更新；
- 状态颜色一律从 ``JwThemeManager`` 的 success / warning / danger 令牌取，
  不硬编码；``paintEvent`` 内无任何 I/O。
"""

import os
import re
import threading
import time
from dataclasses import dataclass, field, replace
from enum import Enum

from PyQt5.QtCore import (
    QAbstractListModel,
    QEvent,
    QModelIndex,
    QObject,
    QSize,
    QSortFilterProxyModel,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt5.QtGui import (
    QColor,
    QDesktopServices,
    QPainter,
    QPen,
)
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QToolTip,
    QVBoxLayout,
    QWidget,
)


# ---- 状态枚举 ----
class JwJobState(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMEOUT = "TIMEOUT"


TERMINAL_STATES = {
    JwJobState.SUCCESS,
    JwJobState.FAILED,
    JwJobState.CANCELLED,
    JwJobState.TIMEOUT,
}
FAILED_STATES = {JwJobState.FAILED, JwJobState.CANCELLED, JwJobState.TIMEOUT}

STATE_LABEL = {
    JwJobState.QUEUED: "排队",
    JwJobState.RUNNING: "运行中",
    JwJobState.SUCCESS: "成功",
    JwJobState.FAILED: "失败",
    JwJobState.CANCELLED: "已取消",
    JwJobState.TIMEOUT: "超时",
}

# ---- 模型角色 ----
JOB_ID_ROLE = Qt.UserRole + 1
NAME_ROLE = Qt.UserRole + 2
STATE_ROLE = Qt.UserRole + 3
STARTED_ROLE = Qt.UserRole + 4
FINISHED_ROLE = Qt.UserRole + 5
ELAPSED_ROLE = Qt.UserRole + 6
LOG_PATH_ROLE = Qt.UserRole + 7
RESULT_DIR_ROLE = Qt.UserRole + 8
ERROR_ROLE = Qt.UserRole + 9


def _resolve_theme_manager(widget):
    """从父级链或 QApplication 上找 JwThemeManager，找不到返回 None。"""
    node = widget
    while node is not None:
        manager = getattr(node, "theme_manager", None)
        if manager is not None:
            return manager
        node = node.parent()
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance()
    return getattr(app, "theme_manager", None) if app is not None else None


def _current_theme(manager):
    if manager is None:
        return None
    try:
        return manager.get_theme(manager.current_theme)
    except Exception:
        return None


def state_color(state, manager):
    """按状态取主题色；找不到主题时回退到调色板中性灰。"""
    theme = _current_theme(manager)
    if theme is not None:
        mapping = {
            JwJobState.QUEUED: theme.text_muted,
            JwJobState.RUNNING: theme.warning,
            JwJobState.SUCCESS: theme.success,
            JwJobState.FAILED: theme.danger,
            JwJobState.CANCELLED: theme.text_muted,
            JwJobState.TIMEOUT: theme.danger,
        }
        color = mapping.get(state)
        if color:
            return color
    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtGui import QPalette

    palette = QApplication.palette() if QApplication.instance() else None
    if palette is not None:
        if state in FAILED_STATES:
            return palette.color(QPalette.WindowText).name()
        return palette.color(QPalette.Mid).name()
    return "#888888"


# ---- 数据类 ----
@dataclass
class JwJobStatus:
    job_id: str
    name: str = ""
    state: str = JwJobState.QUEUED
    started_at: float = 0.0
    finished_at: float = 0.0
    elapsed: int = 0
    log_path: str = ""
    result_dir: str = ""
    error: str = ""
    stage: str = "run"
    lsf_ids: list = field(default_factory=list)

    def to_dict(self):
        return {
            "job_id": self.job_id,
            "name": self.name,
            "state": str(self.state),
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed": self.elapsed,
            "log_path": self.log_path,
            "result_dir": self.result_dir,
            "error": self.error,
            "stage": self.stage,
            "lsf_ids": list(self.lsf_ids),
        }


# ---- 模型 ----
class JwJobModel(QAbstractListModel):
    """维护作业列表，按插入顺序稳定排列；upsert 幂等。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._jobs = []
        self._index = {}

    def clear(self):
        self.beginResetModel()
        self._jobs = []
        self._index = {}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return len(self._jobs)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._jobs):
            return None
        job = self._jobs[index.row()]
        if role == Qt.DisplayRole:
            return job.name or job.job_id
        if role == Qt.ToolTipRole:
            return self._tooltip(job)
        if role == JOB_ID_ROLE:
            return job.job_id
        if role == NAME_ROLE:
            return job.name
        if role == STATE_ROLE:
            return job.state
        if role == STARTED_ROLE:
            return job.started_at
        if role == FINISHED_ROLE:
            return job.finished_at
        if role == ELAPSED_ROLE:
            return job.elapsed
        if role == LOG_PATH_ROLE:
            return job.log_path
        if role == RESULT_DIR_ROLE:
            return job.result_dir
        if role == ERROR_ROLE:
            return job.error
        return None

    @staticmethod
    def _tooltip(job):
        lines = [
            "%s — %s" % (job.name or job.job_id, STATE_LABEL.get(job.state, job.state)),
        ]
        if job.elapsed:
            lines.append("耗时：%s" % _format_elapsed(job.elapsed))
        if job.log_path:
            lines.append("日志：%s" % job.log_path)
        if job.error:
            lines.append("错误：%s" % job.error[:120])
        return "\n".join(lines)

    # ---- 写入（主线程） ----
    def upsert(self, job_id, name=None, state=None, **fields):
        now = time.time()
        row = self._index.get(job_id)
        if row is not None:
            old = self._jobs[row]
            updates = {}
            if name is not None and name != old.name:
                updates["name"] = name
            if state is not None and state != old.state:
                updates["state"] = state
                if state == JwJobState.RUNNING and not old.started_at:
                    updates["started_at"] = now
                if state in TERMINAL_STATES:
                    updates["finished_at"] = now
                    if old.started_at:
                        updates["elapsed"] = int(now - old.started_at)
            for key, value in fields.items():
                if value is not None and getattr(old, key, None) != value:
                    updates[key] = value
            if updates:
                self._jobs[row] = replace(old, **updates)
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [Qt.DisplayRole, Qt.ToolTipRole, STATE_ROLE, ELAPSED_ROLE, LOG_PATH_ROLE, ERROR_ROLE])
            return self._jobs[row]

        job = JwJobStatus(
            job_id=job_id,
            name=name or job_id,
            state=state or JwJobState.QUEUED,
            started_at=now if state == JwJobState.RUNNING else 0.0,
            log_path=fields.get("log_path", "") or "",
            result_dir=fields.get("result_dir", "") or "",
            error=fields.get("error", "") or "",
            stage=fields.get("stage", "run"),
            lsf_ids=list(fields.get("lsf_ids", []) or []),
        )
        row = len(self._jobs)
        self.beginInsertRows(QModelIndex(), row, row)
        self._jobs.append(job)
        self._index[job_id] = row
        self.endInsertRows()
        return job

    def job_at(self, row):
        if 0 <= row < len(self._jobs):
            return self._jobs[row]
        return None

    def job_by_id(self, job_id):
        row = self._index.get(job_id)
        return self._jobs[row] if row is not None else None

    def all_jobs(self):
        return list(self._jobs)

    def counts(self):
        result = {state: 0 for state in JwJobState}
        for job in self._jobs:
            result[job.state] = result.get(job.state, 0) + 1
        return result

    def tick_elapsed(self):
        """刷新运行中作业的耗时；只通知发生变化的行。"""
        now = time.time()
        changed = []
        for row, job in enumerate(self._jobs):
            if job.state == JwJobState.RUNNING and job.started_at:
                elapsed = int(now - job.started_at)
                if elapsed != job.elapsed:
                    self._jobs[row] = replace(job, elapsed=elapsed)
                    changed.append(row)
        if changed:
            first = self.index(changed[0], 0)
            last = self.index(changed[-1], 0)
            self.dataChanged.emit(first, last, [ELAPSED_ROLE, Qt.ToolTipRole])
        return changed


def _format_elapsed(seconds):
    seconds = int(seconds or 0)
    if seconds < 60:
        return "%ds" % seconds
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return "%dm%02ds" % (minutes, seconds)
    hours, minutes = divmod(minutes, 60)
    return "%dh%02dm" % (hours, minutes)


# ---- 过滤代理 ----
class JwJobFilterProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._show_failed_only = False

    def set_show_failed_only(self, enabled):
        if self._show_failed_only == enabled:
            return
        self._show_failed_only = enabled
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        if not self._show_failed_only:
            return True
        index = self.sourceModel().index(row, 0, parent)
        state = index.data(STATE_ROLE)
        return state in FAILED_STATES


# ---- 色块委托 ----
class JwJobTileDelegate(QStyledItemDelegate):
    """绘制圆角小方块，颜色随状态与主题变化；paintEvent 无 I/O。"""

    TILE_SIZE = 24

    def __init__(self, parent=None, theme_manager=None):
        super().__init__(parent)
        self._theme_manager = theme_manager

    def set_theme_manager(self, manager):
        self._theme_manager = manager

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        selected = bool(option.state & QStyle_State_Selected)
        if selected:
            painter.fillRect(option.rect, QColor(0, 0, 0, 0))

        tile_rect = option.rect
        tile = tile_rect.adjusted(
            (tile_rect.width() - self.TILE_SIZE) // 2,
            (tile_rect.height() - self.TILE_SIZE) // 2,
            -((tile_rect.width() - self.TILE_SIZE) // 2),
            -((tile_rect.height() - self.TILE_SIZE) // 2),
        )
        if tile.width() > self.TILE_SIZE:
            tile.setWidth(self.TILE_SIZE)
            tile.moveLeft(tile_rect.center().x() - self.TILE_SIZE // 2)
        if tile.height() > self.TILE_SIZE:
            tile.setHeight(self.TILE_SIZE)
            tile.moveTop(tile_rect.center().y() - self.TILE_SIZE // 2)

        state = index.data(STATE_ROLE)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(state_color(state, self._theme_manager)))
        painter.drawRoundedRect(tile, 5, 5)

        if selected:
            accent = _current_theme(self._theme_manager)
            color = QColor(accent.accent if accent else "#2C7BE5")
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(color, 2))
            painter.drawRoundedRect(tile.adjusted(1, 1, -1, -1), 5, 5)

        painter.restore()

    def sizeHint(self, option, index):
        return option.rect.size() if option.rect.isValid() else super().sizeHint(option, index)

    def helpEvent(self, event, view, option, index):
        if event.type() == QEvent.ToolTip:
            QToolTip.showText(event.globalPos(), index.data(Qt.ToolTipRole) or "", view)
            return True
        return False


# QStyle 在上方 widgets 导入中已引入，State_Selected 用于判断选中态。
from PyQt5.QtWidgets import QStyle  # noqa: E402

QStyle_State_Selected = QStyle.State_Selected


# ---- 色块网格视图 ----
class JwJobTileView(QListView):
    """IconMode 静态网格，自动换行；不逐作业创建 QWidget。"""

    def __init__(self, parent=None, theme_manager=None):
        super().__init__(parent)
        self._theme_manager = theme_manager
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setGridSize(self._grid_size())
        self.setSpacing(2)
        self.setIconSize(self._grid_size())
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setSelectionRectVisible(False)
        self.setMouseTracking(True)
        self.setWrapping(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        delegate = JwJobTileDelegate(self, theme_manager=theme_manager)
        self.setItemDelegate(delegate)
        self.setObjectName("jobTileView")

    @staticmethod
    def _grid_size():
        return QSize(32, 32)

    def set_theme_manager(self, manager):
        self._theme_manager = manager
        delegate = self.itemDelegate()
        if isinstance(delegate, JwJobTileDelegate):
            delegate.set_theme_manager(manager)
        self.viewport().update()

    def changeEvent(self, event):
        if event.type() == QEvent.StyleChange:
            self.viewport().update()
        super().changeEvent(event)


# ---- 阶段监控 ----
class JwDot(QWidget):
    """状态圆点，颜色通过 set_color 设置；WA_StyledBackground 便于 QSS。"""

    def __init__(self, color="#888888", size=10, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._color = color

    def set_color(self, color):
        if self._color != color:
            self._color = color
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self._color))
        painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))


class JwStageCard(QFrame):
    clicked = pyqtSignal(str)

    def __init__(self, key, label, parent=None):
        super().__init__(parent)
        self.setObjectName("jobStageCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._key = key
        self._theme_manager = _resolve_theme_manager(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.dot = JwDot()
        self.title_label = QLabel(label)
        self.title_label.setObjectName("jobStageTitle")
        self.count_label = QLabel("0/0")
        self.count_label.setObjectName("jobStageCount")
        top.addWidget(self.dot)
        top.addWidget(self.title_label)
        top.addStretch()
        top.addWidget(self.count_label)
        layout.addLayout(top)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setObjectName("jobStageProgress")
        layout.addWidget(self.progress)
        self.setCursor(Qt.PointingHandCursor)

    def key(self):
        return self._key

    def set_state(self, state):
        theme = _current_theme(self._theme_manager)
        if state == "active":
            color = theme.warning if theme else "#f0ad4e"
        elif state == "done":
            color = theme.success if theme else "#28a745"
        else:
            color = theme.text_muted if theme else "#888888"
        self.dot.set_color(color)

    def set_progress(self, fraction, count_text):
        self.progress.setValue(int(max(0, min(1, fraction)) * 100))
        self.count_label.setText(count_text)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._key)
        super().mousePressEvent(event)


class JwStageMonitor(QWidget):
    """横向阶段卡 + 可展开子任务列表；阶段状态由作业聚合。"""

    STAGE_KEYS = ["config", "submit", "run", "collect"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme_manager = _resolve_theme_manager(self)
        self._jobs = []
        self.setObjectName("jobStageMonitor")
        self.setAttribute(Qt.WA_StyledBackground, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._cards = {}
        row = QHBoxLayout()
        row.setSpacing(8)
        for key, label in zip(
            self.STAGE_KEYS, ["配置", "提交作业", "批处理运行", "结果收集"]
        ):
            card = JwStageCard(key, label, self)
            card.clicked.connect(self._on_card_clicked)
            row.addWidget(card, 1)
            self._cards[key] = card
        layout.addLayout(row)

        self.detail_list = QListWidget()
        self.detail_list.setObjectName("jobStageDetail")
        self.detail_list.setMaximumHeight(120)
        self.detail_list.hide()
        layout.addWidget(self.detail_list)
        self._active_key = "run"

    def set_jobs(self, jobs):
        self._jobs = list(jobs or [])
        self._refresh_detail()

    def _on_card_clicked(self, key):
        if self._active_key == key and self.detail_list.isVisible():
            self.detail_list.hide()
            return
        self._active_key = key
        self._refresh_detail()
        self.detail_list.show()

    def _refresh_detail(self):
        self.detail_list.clear()
        if self._active_key == "run":
            for job in self._jobs:
                text = "[%s] %s" % (
                    STATE_LABEL.get(job.state, str(job.state)),
                    job.name or job.job_id,
                )
                self.detail_list.addItem(text)
        elif self._active_key == "config":
            self.detail_list.addItem("解析 PEX 配置、创建设计列表")
        elif self._active_key == "submit":
            self.detail_list.addItem("生成并提交 run_pex 脚本")
        else:
            self.detail_list.addItem("汇总 result 目录与失败作业")


# ---- 可嵌入监控组件 ----
class JwJobMonitor(QWidget):
    """可嵌入的作业监控：顶部阶段条 + 中部色块网格 + 右侧详情 + 汇总与过滤。

    作为只读渲染层嵌入各功能页（例如 PEX 的 Log 标签），只监控传入功能自身的
    日志/结果目录，不跨功能共享数据；每个功能页各自持有一个实例即可。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("jobMonitor")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._theme_manager = _resolve_theme_manager(self)

        self.model = JwJobModel(self)
        self.proxy = JwJobFilterProxy(self)
        self.proxy.setSourceModel(self.model)

        self.source = JwJobStatusSource(self)
        self.source.job_status_changed.connect(self._on_job_status)
        self.source.batch_summary_changed.connect(self._on_summary)
        self.source.batch_reset.connect(self._on_reset)

        self._build_ui()

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._tick_elapsed)
        self._running_count = 0
        self._selected_job_id = None

    # ---- UI 构建 ----
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        root.addWidget(self._build_summary_bar())

        splitter = QFrame()
        splitter.setObjectName("jobMonitorBody")
        splitter.setAttribute(Qt.WA_StyledBackground, True)
        body = QHBoxLayout(splitter)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)
        body.addWidget(self._build_center(), 3)
        body.addWidget(self._build_detail_panel(), 2)
        root.addWidget(splitter, 1)

    def _build_summary_bar(self):
        bar = QFrame()
        bar.setObjectName("jobSummaryBar")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(14)

        self.total_label = QLabel("0")
        self.total_label.setObjectName("jobTotalLabel")
        self.queued_label = self._count_label()
        self.running_label = self._count_label()
        self.success_label = self._count_label()
        self.failed_label = self._count_label()

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setObjectName("jobSummaryProgress")
        self.progress.setFixedHeight(14)

        self.fail_filter = QCheckBox("只看失败")
        self.fail_filter.setObjectName("jobFailFilter")
        self.fail_filter.toggled.connect(self.proxy.set_show_failed_only)

        layout.addWidget(QLabel("总数"))
        layout.addWidget(self.total_label)
        layout.addSpacing(8)
        layout.addWidget(self._stat("排队", self.queued_label))
        layout.addWidget(self._stat("运行", self.running_label))
        layout.addWidget(self._stat("成功", self.success_label))
        layout.addWidget(self._stat("失败", self.failed_label))
        layout.addWidget(self.progress, 1)
        layout.addWidget(self.fail_filter)
        return bar

    @staticmethod
    def _count_label():
        label = QLabel("0")
        label.setObjectName("jobCountLabel")
        label.setAlignment(Qt.AlignCenter)
        label.setMinimumWidth(24)
        return label

    @staticmethod
    def _stat(title, value_label):
        box = QFrame()
        box.setObjectName("jobStatBox")
        box.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(box)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(4)
        t = QLabel(title)
        t.setObjectName("jobStatTitle")
        lay.addWidget(t)
        lay.addWidget(value_label)
        return box

    def _build_center(self):
        center = QWidget()
        center.setObjectName("jobMonitorCenter")
        center.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(center)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.stage_monitor = JwStageMonitor(center)
        layout.addWidget(self.stage_monitor)

        self.tile_view = JwJobTileView(center, theme_manager=self._theme_manager)
        self.tile_view.setModel(self.proxy)
        self.tile_view.clicked.connect(self._on_tile_clicked)
        layout.addWidget(self.tile_view, 1)
        return center

    def _build_detail_panel(self):
        panel = QFrame()
        panel.setObjectName("jobDetailPanel")
        panel.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        self.detail_title = QLabel("作业详情")
        self.detail_title.setObjectName("jobDetailTitle")
        layout.addWidget(self.detail_title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        self.detail_name = self._detail_field("作业", grid, 0)
        self.detail_state = self._detail_field("状态", grid, 1)
        self.detail_elapsed = self._detail_field("耗时", grid, 2)
        self.detail_log = self._detail_field("日志", grid, 3)
        self.detail_result = self._detail_field("结果目录", grid, 4)
        layout.addLayout(grid)

        self.open_log_btn = QPushButton("打开日志")
        self.open_log_btn.setObjectName("jobOpenLogBtn")
        self.open_log_btn.setEnabled(False)
        self.open_log_btn.clicked.connect(self._open_log)
        layout.addWidget(self.open_log_btn)

        self.detail_log_view = QPlainTextEdit()
        self.detail_log_view.setObjectName("logView")
        self.detail_log_view.setReadOnly(True)
        layout.addWidget(self.detail_log_view, 1)
        return panel

    @staticmethod
    def _detail_field(title, grid, row):
        label = QLabel(title)
        label.setObjectName("jobDetailLabel")
        value = QLineEdit()
        value.setReadOnly(True)
        value.setObjectName("jobDetailValue")
        grid.addWidget(label, row, 0)
        grid.addWidget(value, row, 1)
        return value

    # ---- 信号槽（主线程） ----
    def _on_job_status(self, job_id, state, info):
        job = self.model.upsert(
            job_id,
            name=info.get("name"),
            state=JwJobState(state) if state else None,
            log_path=info.get("log_path"),
            result_dir=info.get("result_dir"),
            error=info.get("error"),
            stage=info.get("stage"),
            lsf_ids=info.get("lsf_ids"),
        )
        if self._selected_job_id == job_id:
            self._show_job_detail(job)
        if state == JwJobState.RUNNING and not self._tick_timer.isActive():
            self._tick_timer.start()

    def _on_summary(self, summary):
        self._refresh_summary(summary)
        self.stage_monitor.set_jobs(self.model.all_jobs())
        stages = summary.get("stages", [])
        for stage in stages:
            card = self.stage_monitor._cards.get(stage["key"])
            if card is None:
                continue
            card.set_state(stage["state"])
            card.set_progress(stage["progress"], stage["count_text"])
        self._running_count = summary.get("running", 0)
        if self._running_count == 0 and self._tick_timer.isActive():
            self._tick_timer.stop()
        elif self._running_count > 0 and not self._tick_timer.isActive():
            self._tick_timer.start()

    def _on_reset(self):
        self.model.clear()
        self._selected_job_id = None
        self._detail_clear()

    def _refresh_summary(self, summary):
        self.total_label.setText(str(summary.get("total", 0)))
        self.queued_label.setText(str(summary.get("queued", 0)))
        self.running_label.setText(str(summary.get("running", 0)))
        self.success_label.setText(str(summary.get("success", 0)))
        self.failed_label.setText(str(summary.get("failed", 0)))
        total = summary.get("total", 0) or 0
        done = summary.get("done", 0) or 0
        percent = int(done * 100 / total) if total else 0
        self.progress.setValue(percent)
        self.progress.setFormat("%d/%d" % (done, total) if total else "%v")

    def _tick_elapsed(self):
        changed = self.model.tick_elapsed()
        if self._selected_job_id:
            job = self.model.job_by_id(self._selected_job_id)
            if job is not None:
                self._show_job_detail(job)
        return changed

    # ---- 详情 ----
    def _on_tile_clicked(self, proxy_index):
        source_index = self.proxy.mapToSource(proxy_index)
        job = self.model.job_at(source_index.row())
        if job is None:
            return
        self._selected_job_id = job.job_id
        self._show_job_detail(job)

    def _show_job_detail(self, job):
        self.detail_name.setText(job.name or job.job_id)
        self.detail_state.setText(STATE_LABEL.get(job.state, str(job.state)))
        self.detail_elapsed.setText(_format_elapsed(job.elapsed))
        self.detail_log.setText(job.log_path)
        self.detail_result.setText(job.result_dir)
        self.detail_log_view.setPlainText(job.error or "")
        self.open_log_btn.setEnabled(bool(job.log_path) and os.path.isfile(job.log_path))

    def _detail_clear(self):
        for widget in (
            self.detail_name,
            self.detail_state,
            self.detail_elapsed,
            self.detail_log,
            self.detail_result,
        ):
            widget.clear()
        self.detail_log_view.clear()
        self.open_log_btn.setEnabled(False)

    def _open_log(self):
        path = self.detail_log.text().strip()
        if path and os.path.isfile(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ---- 外部接入（通用：各功能页把自身日志/结果目录/结束信号接进来） ----
    def watch_log(self, path):
        self.source.watch(path)

    def set_result_dirs(self, dirs):
        self.source.set_result_dirs(dirs)

    def on_run_done(self, success, error):
        self.source.mark_batch_finished(success, error)

    def changeEvent(self, event):
        if event.type() == QEvent.StyleChange:
            self._theme_manager = _resolve_theme_manager(self)
            self.tile_view.set_theme_manager(self._theme_manager)
            self.stage_monitor.update()
            for card in self.stage_monitor._cards.values():
                card._theme_manager = self._theme_manager
        super().changeEvent(event)


# ---- 状态来源（只读观察者） ----
class JwJobStatusSource(QObject):
    """增量解析 PEX 日志 + 轮询结果目录；外部逐作业回调走 adopt_external_callback。"""

    job_status_changed = pyqtSignal(str, str, dict)
    batch_summary_changed = pyqtSignal(dict)
    batch_reset = pyqtSignal()

    # === 日志正则（按真实日志格式调整的位置） ===
    RE_TOTAL = re.compile(r"Total\s+jobs:\s*(\d+)")
    RE_BEGIN = re.compile(r"\[Run\s+(\d+)/(\d+)\]:\s+Begin\s+(\S+)")
    RE_DONE = re.compile(r"\[Done\s+(\d+)/(\d+)\]:\s+(OK|STOP|FAIL)\s+(\S+)")
    RE_DONE_RET = re.compile(r"\[Done\s+\d+/\d+\]:\s+FAIL\s+\S+\s+\(ret=([^)]*)\)")
    RE_ERROR_LOG = re.compile(r"^\s*\|\-\s*(Error|Stdout)\s+log:\s*(\S.*)$")
    RE_LSF_JOB = re.compile(r"Job\s*<(\d+)>")
    RE_BATCH_STARTED = re.compile(r"Batch\s+started")
    RE_BATCH_FINISHED = re.compile(r"Batch\s+finished")

    def __init__(self, parent=None, poll_interval_ms=250):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._log_path = ""
        self._pos = 0
        self._inode = None
        self._result_dirs = []
        self._pending = []
        self._jobs = {}
        self._total = 0
        self._last_done_job_id = None
        self._dir_scan_counter = 0
        self._last_summary = None

        self._timer = QTimer(self)
        self._timer.setInterval(poll_interval_ms)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    # ---- 对外接口 ----
    def watch(self, log_path, result_dirs=None):
        with self._lock:
            self._log_path = log_path or ""
            self._pos = 0
            self._inode = None
            self._jobs = {}
            self._total = 0
            self._last_done_job_id = None
            self._pending = []
            self._last_summary = None
            if result_dirs is not None:
                self._result_dirs = list(result_dirs)
        self.batch_reset.emit()
        self._poll()
        self._emit_summary(force=True)

    def set_result_dirs(self, dirs):
        with self._lock:
            self._result_dirs = list(dirs or [])

    def mark_batch_finished(self, success, error):
        """批处理结束时把仍在运行的作业收敛；不改动 pex 执行流程。"""
        changed = []
        with self._lock:
            for job_id, job in self._jobs.items():
                if job["state"] not in TERMINAL_STATES:
                    job["state"] = JwJobState.FAILED if not success else JwJobState.SUCCESS
                    job["finished_at"] = time.time()
                    if job.get("started_at"):
                        job["elapsed"] = int(job["finished_at"] - job["started_at"])
                    if not success and error and not job.get("error"):
                        job["error"] = str(error)
                    changed.append(job_id)
        for job_id in changed:
            job = self._jobs.get(job_id)
            if job:
                self.job_status_changed.emit(job_id, job["state"], dict(job))
        self._emit_summary(force=True)

    def adopt_external_callback(self):
        """返回线程安全的推送回调：fn(job_id, name=None, state=None, **info)。

        供将来接入 pexRunner 的逐作业回调；推送的数据在下次定时器 tick 于
        主线程消费，避免工作线程直接操作 QWidget。
        """
        source = self

        def _push(job_id, name=None, state=None, **info):
            with source._lock:
                source._pending.append((job_id, name, state, dict(info)))

        return _push

    def stop(self):
        self._timer.stop()

    # ---- 主循环（主线程） ----
    def _poll(self):
        with self._lock:
            pending = self._pending
            self._pending = []
            path = self._log_path
            pos = self._pos
            inode = self._inode
            jobs = self._jobs

        changed = []
        for job_id, name, state, info in pending:
            self._apply_update(jobs, job_id, name, state, info, changed)

        new_text, new_pos, new_inode = self._read_incremental(path, pos, inode)
        if new_text:
            self._parse_log(new_text, jobs, changed)
            with self._lock:
                self._pos = new_pos
                self._inode = new_inode

        self._maybe_poll_dirs(jobs, changed)

        for job_id in changed:
            job = jobs.get(job_id)
            if job:
                self.job_status_changed.emit(job_id, job["state"], dict(job))
        self._emit_summary()

    # ---- 增量读取（仅取新字节） ----
    def _read_incremental(self, path, pos, inode):
        if not path or not os.path.isfile(path):
            return "", pos, inode
        try:
            stat = os.stat(path)
        except OSError:
            return "", pos, inode
        current_inode = stat.st_ino
        if inode is not None and current_inode != inode:
            pos = 0
        if stat.st_size < pos:
            pos = 0
        if pos >= stat.st_size:
            return "", stat.st_size, current_inode
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                handle.seek(pos)
                text = handle.read()
        except OSError:
            return "", pos, current_inode
        return text, pos + len(text.encode("utf-8", errors="replace")), current_inode

    # ---- 日志解析（按真实格式调整 RE_TOTAL/RE_BEGIN/RE_DONE） ----
    def _parse_log(self, text, jobs, changed):
        for raw_line in text.split("\n"):
            line = raw_line.lstrip("\r").rstrip("\r")
            if not line.strip():
                continue

            if self.RE_BATCH_STARTED.search(line) or "Start PEX Batch Run" in line:
                self._total = 0
                continue
            if self.RE_BATCH_FINISHED.search(line):
                continue

            match = self.RE_TOTAL.search(line)
            if match:
                self._total = int(match.group(1))
                continue

            match = self.RE_BEGIN.search(line)
            if match:
                script = match.group(3)
                job_id = self._job_id_from_script(script)
                self._apply_update(
                    jobs,
                    job_id,
                    name=self._name_from_script(script),
                    state=JwJobState.RUNNING,
                    info={"log_path": self._per_job_log(script)},
                    changed=changed,
                )
                continue

            match = self.RE_DONE.search(line)
            if match:
                state_text = match.group(3)
                script = match.group(4)
                job_id = self._job_id_from_script(script)
                if state_text == "OK":
                    state = JwJobState.SUCCESS
                elif state_text == "STOP":
                    state = JwJobState.CANCELLED
                else:
                    state = JwJobState.FAILED
                self._apply_update(
                    jobs,
                    job_id,
                    name=self._name_from_script(script),
                    state=state,
                    info={"log_path": self._per_job_log(script)},
                    changed=changed,
                )
                self._last_done_job_id = job_id
                continue

            match = self.RE_ERROR_LOG.match(line)
            if match and self._last_done_job_id is not None:
                job = jobs.get(self._last_done_job_id)
                if job is not None:
                    kind = match.group(1)
                    snippet = match.group(2)
                    if kind == "Error":
                        if job.get("error") != snippet:
                            job["error"] = snippet
                            if self._last_done_job_id not in changed:
                                changed.append(self._last_done_job_id)
                    else:
                        if job.get("log_path") != snippet and os.path.isfile(snippet):
                            job["log_path"] = snippet
                            if self._last_done_job_id not in changed:
                                changed.append(self._last_done_job_id)
                continue

            lsf_ids = self.RE_LSF_JOB.findall(line)
            if lsf_ids and self._last_done_job_id is not None:
                job = jobs.get(self._last_done_job_id)
                if job is not None:
                    existing = set(job.get("lsf_ids", []))
                    if set(lsf_ids) - existing:
                        job["lsf_ids"] = sorted(existing | set(lsf_ids))
                        if self._last_done_job_id not in changed:
                            changed.append(self._last_done_job_id)

    @staticmethod
    def _job_id_from_script(script):
        return script

    @staticmethod
    def _name_from_script(script):
        """从脚本路径取展示名；真实环境可按目录/命名规则调整。"""
        directory = os.path.basename(os.path.dirname(script.rstrip(os.sep)))
        if directory and directory not in (".", "/"):
            return directory
        return os.path.splitext(os.path.basename(script))[0]

    @staticmethod
    def _per_job_log(script):
        return os.path.join(os.path.dirname(script), "run.log")

    # ---- 结果目录轮询（轻量、节流；按真实标记调整） ----
    def _maybe_poll_dirs(self, jobs, changed):
        with self._lock:
            dirs = list(self._result_dirs)
        if not dirs:
            return
        self._dir_scan_counter = (self._dir_scan_counter + 1) % 8
        if self._dir_scan_counter != 0:
            return
        for result_dir in dirs:
            if not os.path.isdir(result_dir):
                continue
            try:
                entries = os.listdir(result_dir)
            except OSError:
                continue
            # 真实环境按实际产物文件调整：这里仅匹配常见成功/失败标记。
            for entry in entries:
                lowered = entry.lower()
                job_id = os.path.splitext(entry)[0]
                job = jobs.get(job_id)
                if job is None:
                    continue
                if "fail" in lowered or "error" in lowered:
                    if job["state"] == JwJobState.RUNNING:
                        self._apply_update(
                            jobs, job_id, state=JwJobState.FAILED,
                            info={"result_dir": result_dir}, changed=changed,
                        )
                elif "done" in lowered or "success" in lowered:
                    if job["state"] == JwJobState.RUNNING:
                        self._apply_update(
                            jobs, job_id, state=JwJobState.SUCCESS,
                            info={"result_dir": result_dir}, changed=changed,
                        )

    # ---- 应用单次更新 ----
    def _apply_update(self, jobs, job_id, name, state, info, changed):
        now = time.time()
        job = jobs.get(job_id)
        dirty = False
        if job is None:
            job = {
                "job_id": job_id,
                "name": name or job_id,
                "state": JwJobState.QUEUED,
                "started_at": 0.0,
                "finished_at": 0.0,
                "elapsed": 0,
                "log_path": "",
                "result_dir": "",
                "error": "",
                "stage": "run",
                "lsf_ids": [],
            }
            jobs[job_id] = job
            dirty = True
        if name is not None and name != job.get("name"):
            job["name"] = name
            dirty = True
        if state is not None and state != job.get("state"):
            job["state"] = state
            if state == JwJobState.RUNNING and not job.get("started_at"):
                job["started_at"] = now
            if state in TERMINAL_STATES:
                job["finished_at"] = now
                if job.get("started_at"):
                    job["elapsed"] = int(now - job["started_at"])
            dirty = True
        for key, value in (info or {}).items():
            if value is not None and value != job.get(key):
                job[key] = value
                dirty = True
        if dirty and job_id not in changed:
            changed.append(job_id)

    # ---- 汇总 ----
    def _emit_summary(self, force=False):
        with self._lock:
            jobs = list(self._jobs.values())
            total = self._total or len(jobs)

        counts = {state: 0 for state in JwJobState}
        for job in jobs:
            counts[job["state"]] = counts.get(job["state"], 0) + 1
        done = (
            counts[JwJobState.SUCCESS]
            + counts[JwJobState.FAILED]
            + counts[JwJobState.CANCELLED]
            + counts[JwJobState.TIMEOUT]
        )
        running = counts[JwJobState.RUNNING]
        queued = counts[JwJobState.QUEUED]

        if total == 0:
            stage = 0
        elif done == 0 and running == 0:
            stage = 1
        elif 0 < done < total or running > 0:
            stage = 2
        else:
            stage = 3

        run_fraction = (done / total) if total else 0.0
        stages = [
            self._stage_info("config", stage, 0, 1, 1 if stage > 0 else 0),
            self._stage_info("submit", stage, 1, 1, 1 if stage > 1 else 0),
            self._stage_info("run", stage, 2, total, done, run_fraction),
            self._stage_info("collect", stage, 3, 1, 1 if stage > 2 else 0),
        ]

        summary = {
            "total": total,
            "queued": queued,
            "running": running,
            "success": counts[JwJobState.SUCCESS],
            "failed": (
                counts[JwJobState.FAILED]
                + counts[JwJobState.CANCELLED]
                + counts[JwJobState.TIMEOUT]
            ),
            "done": done,
            "stage": stage,
            "stages": stages,
        }
        if not force and summary == self._last_summary:
            return
        self._last_summary = summary
        self.batch_summary_changed.emit(summary)

    @staticmethod
    def _stage_info(key, current_stage, index, total, done, fraction=None):
        if current_stage > index:
            state = "done"
        elif current_stage == index:
            state = "active"
        else:
            state = "pending"
        if fraction is None:
            fraction = 1.0 if state == "done" else 0.0
        count_text = "%d/%d" % (done, total) if total else "—"
        return {
            "key": key,
            "state": state,
            "progress": fraction,
            "count_text": count_text,
        }
