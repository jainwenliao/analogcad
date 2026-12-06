# -*- coding: utf-8 -*-
"""可复用的文件日志记录与 PyQt 实时查看组件。

设计要点（参考常见的 Python / PyQt 日志实践）：
- 记录端基于标准库 ``logging``：线程安全、成熟、无第三方依赖；
- 展示端基于 ``QTimer`` 增量读取文件，而不是 ``QFileSystemWatcher``，
  这样既能看到本进程日志，也能看到外部脚本 / LSF 作业写入同一文件的日志，
  在 NFS 等共享文件系统上更可靠；
- 记录与展示解耦：任何功能只要拿到日志路径，就能复用 ``JwLogView`` 实时展示。

典型用法::

    recorder = JwLogRecorder("/path/to/run.log")
    recorder.info("start")
    recorder.warning("something to note")
    recorder.exception("failed")          # 在 except 块中记录堆栈

    view = JwLogView(parent)
    view.attach_recorder(recorder)        # 或 view.watch_file(path)
"""

import logging
import os
from logging.handlers import RotatingFileHandler

from PyQt5.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QTextCursor
from PyQt5.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class JwLogRecorder:
    """线程安全的文件日志记录器。

    多个功能各自创建实例、指向不同日志文件即可；同一文件同时被外部脚本
    追加写入也没有问题。实例关闭后再次调用记录方法会静默忽略。
    """

    DEFAULT_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
    DEFAULT_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
    SEPARATOR = "=" * 78

    def __init__(
        self,
        log_file,
        level=logging.INFO,
        echo=False,
        max_bytes=0,
        backup_count=3,
        logger_name=None,
    ):
        if not log_file:
            raise ValueError("log_file is required")
        self.log_file = os.path.abspath(os.path.expanduser(log_file))
        parent = os.path.dirname(self.log_file)
        if parent:
            os.makedirs(parent, exist_ok=True)

        self._closed = False
        self._logger = logging.getLogger(
            logger_name or "analogcad.log.%s" % id(self)
        )
        self._logger.setLevel(level)
        self._logger.propagate = False
        for handler in list(self._logger.handlers):
            self._logger.removeHandler(handler)
            handler.close()

        formatter = logging.Formatter(
            self.DEFAULT_FORMAT, self.DEFAULT_DATE_FORMAT
        )
        if max_bytes and max_bytes > 0:
            handler = RotatingFileHandler(
                self.log_file,
                maxBytes=max_bytes,
                backupCount=max(1, backup_count),
                encoding="utf-8",
                errors="replace",
            )
        else:
            handler = logging.FileHandler(
                self.log_file,
                mode="a",
                encoding="utf-8",
                errors="replace",
            )
        handler.setFormatter(formatter)
        self._logger.addHandler(handler)

        if echo:
            stream_handler = logging.StreamHandler()
            stream_handler.setFormatter(formatter)
            self._logger.addHandler(stream_handler)

    def debug(self, message="", *args, **kwargs):
        self._log(logging.DEBUG, message, *args, **kwargs)

    def info(self, message="", *args, **kwargs):
        self._log(logging.INFO, message, *args, **kwargs)

    def warning(self, message="", *args, **kwargs):
        self._log(logging.WARNING, message, *args, **kwargs)

    def error(self, message="", *args, **kwargs):
        self._log(logging.ERROR, message, *args, **kwargs)

    def critical(self, message="", *args, **kwargs):
        self._log(logging.CRITICAL, message, *args, **kwargs)

    def success(self, message="", *args, **kwargs):
        """以 INFO 级别记录成功信息，并加上 [OK] 标记。"""
        self._log(logging.INFO, "[OK] " + str(message), *args, **kwargs)

    def exception(self, message="", *args, **kwargs):
        """记录异常堆栈，应在 except 块中调用。"""
        kwargs.setdefault("exc_info", True)
        self._log(logging.ERROR, message, *args, **kwargs)

    def log(self, level, message="", *args, **kwargs):
        self._log(level, message, *args, **kwargs)

    def section(self, title=""):
        """写入一条分节分隔线，便于在长日志中定位阶段。"""
        self._log(logging.INFO, self.SEPARATOR)
        if title:
            self._log(logging.INFO, str(title))
            self._log(logging.INFO, self.SEPARATOR)

    def flush(self):
        if self._closed:
            return
        for handler in self._logger.handlers:
            try:
                handler.flush()
            except Exception:
                pass

    def close(self):
        if self._closed:
            return
        self._closed = True
        for handler in list(self._logger.handlers):
            self._logger.removeHandler(handler)
            try:
                handler.flush()
                handler.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, exc_tb):
        if exc_type is not None:
            self._log(logging.ERROR, "Unhandled exception", exc_info=True)
        self.close()

    def _log(self, level, message, *args, **kwargs):
        if self._closed:
            return
        try:
            self._logger.log(level, message, *args, **kwargs)
        except Exception:
            # 日志失败不应影响业务主流程。
            pass


class JwLogTailer(QObject):
    """按固定间隔增量读取日志文件，并通过信号把新增内容交给界面。"""

    textAppended = pyqtSignal(str)
    cleared = pyqtSignal()
    fileChanged = pyqtSignal(str)
    errorOccurred = pyqtSignal(str)

    def __init__(self, parent=None, interval_ms=500, encoding="utf-8"):
        super().__init__(parent)
        self._path = ""
        self._position = 0
        self._inode = None
        self._encoding = encoding
        self._timer = QTimer(self)
        self._timer.setInterval(max(100, int(interval_ms)))
        self._timer.timeout.connect(self.poll)

    @property
    def path(self):
        return self._path

    def watch(self, path, clear=True):
        """切换监听的日志文件；文件不存在时会等待其出现。"""
        self._path = os.path.abspath(os.path.expanduser(path)) if path else ""
        self._position = 0
        self._inode = None
        if clear:
            self.cleared.emit()
        if self._path:
            self._timer.start()
        else:
            self._timer.stop()

    def start(self):
        if self._path:
            self._timer.start()

    def stop(self):
        self._timer.stop()

    def is_running(self):
        return self._timer.isActive()

    def poll(self):
        """立即读取一次新增内容；watch() 或切换日志后也可手动调用。"""
        path = self._path
        if not path:
            return
        try:
            stat = os.stat(path)
        except OSError:
            return

        inode = getattr(stat, "st_ino", None)
        if self._inode is not None and inode != self._inode:
            # 文件被替换（例如滚动日志），从头读取。
            self._position = 0
            self.cleared.emit()
        elif stat.st_size < self._position:
            # 文件被截断，从头读取。
            self._position = 0
            self.cleared.emit()
        self._inode = inode

        try:
            with open(
                path, "r", encoding=self._encoding, errors="replace"
            ) as f:
                f.seek(self._position)
                data = f.read()
                self._position = f.tell()
        except OSError as e:
            self.errorOccurred.emit(str(e))
            return

        if data:
            self.textAppended.emit(data)
            self.fileChanged.emit(path)


class JwLogView(QWidget):
    """可直接嵌入任意页面的日志查看控件。

    组件只负责展示文件内容；日志如何产生由 ``JwLogRecorder``、外部脚本
    或作业系统决定，因此同一控件可适配所有功能。
    """

    def __init__(self, parent=None, interval_ms=500, title="Log:"):
        super().__init__(parent)
        self.setObjectName("logViewWidget")
        self._title = title

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.auto_scroll_cb = QCheckBox("Auto scroll to bottom")
        self.auto_scroll_cb.setChecked(True)
        self.path_editor = QLineEdit()
        self.path_editor.setObjectName("logPathEditor")
        self.path_editor.setReadOnly(True)
        self.path_editor.setText("Not running")
        self.path_editor.setCursorPosition(0)
        self.path_editor.setMinimumWidth(200)
        self.path_editor.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Fixed
        )

        self._actions_layout = QHBoxLayout()
        self._actions_layout.setSpacing(8)

        self.btn_open = QPushButton("Open Log File")
        self.btn_open.clicked.connect(self.open_log_file)
        self.btn_clear = QPushButton("Clear")
        self.btn_clear.clicked.connect(self.clear)

        toolbar.addWidget(self.auto_scroll_cb)
        toolbar.addSpacing(12)
        toolbar.addWidget(QLabel(title))
        toolbar.addWidget(self.path_editor, 1)
        toolbar.addLayout(self._actions_layout)
        toolbar.addWidget(self.btn_open)
        toolbar.addWidget(self.btn_clear)
        layout.addLayout(toolbar)

        self.text_view = QPlainTextEdit()
        self.text_view.setObjectName("logView")
        self.text_view.setReadOnly(True)
        self.text_view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.text_view.setMaximumBlockCount(20000)
        layout.addWidget(self.text_view, 1)

        self.tailer = JwLogTailer(self, interval_ms=interval_ms)
        self.tailer.cleared.connect(self._on_cleared)
        self.tailer.textAppended.connect(self.append_text)
        self.tailer.fileChanged.connect(self._on_file_changed)
        self.tailer.errorOccurred.connect(self._on_error)

    @property
    def log_file(self):
        return self.tailer.path

    def watch_file(self, path, clear=True):
        """监听指定日志文件；立即读取一次已有内容。"""
        self.path_editor.setText(path or "Not running")
        self.path_editor.setToolTip(path or "")
        self.path_editor.setCursorPosition(0)
        self.tailer.watch(path, clear=clear)
        if path:
            self.tailer.poll()

    def attach_recorder(self, recorder):
        """直接绑定 ``JwLogRecorder`` 实例。"""
        self.watch_file(recorder.log_file)

    def add_action_button(self, text, callback):
        """在日志工具栏中添加业务按钮，返回按钮对象。"""
        button = QPushButton(text)
        button.clicked.connect(callback)
        self._actions_layout.addWidget(button)
        return button

    def append_text(self, text):
        if not text:
            return
        scrollbar = self.text_view.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum() - 4
        self.text_view.moveCursor(QTextCursor.End)
        self.text_view.insertPlainText(text)
        self.text_view.moveCursor(QTextCursor.End)
        if self.auto_scroll_cb.isChecked() or at_bottom:
            scrollbar.setValue(scrollbar.maximum())

    def clear(self):
        self.text_view.clear()

    def flush(self):
        self.tailer.poll()

    def start(self):
        self.tailer.start()

    def stop(self):
        self.tailer.stop()

    def open_log_file(self):
        path = self.tailer.path
        if not path or not os.path.isfile(path):
            QMessageBox.information(
                self, "Info", "Log file has not been generated yet."
            )
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            QMessageBox.warning(
                self, "Warning", "Cannot open log file: %s" % path
            )

    def _on_cleared(self):
        self.clear()

    def _on_file_changed(self, path):
        self.path_editor.setToolTip(path)

    def _on_error(self, message):
        self.path_editor.setToolTip("Log read error: %s" % message)
