# -*- coding: utf-8 -*-
from PyQt5.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from widget.icons import JwIconProvider


class JwAiChatPage(QWidget):
    """AI 聊天界面。发送内容通过 sendRequested 交给外部服务处理。"""

    sendRequested = pyqtSignal(str)

    def __init__(self, theme=None, parent=None):
        super().__init__(parent)
        self._theme = theme

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(8)

        eyebrow = QLabel("AI ASSISTANT")
        eyebrow.setObjectName("page_eyebrow")
        layout.addWidget(eyebrow)

        title = QLabel("AI Chat")
        title.setObjectName("page_title")
        layout.addWidget(title)

        subtitle = QLabel("Chat with the analog circuit design assistant.")
        subtitle.setObjectName("page_subtitle")
        layout.addWidget(subtitle)
        layout.addSpacing(8)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("chat_scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        container.setObjectName("chat_messages")
        self.message_layout = QVBoxLayout(container)
        self.message_layout.setContentsMargins(4, 4, 4, 4)
        self.message_layout.setSpacing(10)
        self.message_layout.addStretch()
        self.scroll.setWidget(container)
        layout.addWidget(self.scroll, 1)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)

        self.input = QLineEdit()
        self.input.setObjectName("chat_input")
        self.input.setPlaceholderText("Ask about your analog design...")
        self.input.setMinimumHeight(36)

        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("primaryBtn")
        self.send_btn.setMinimumHeight(36)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setIconSize(QSize(16, 16))

        input_row.addWidget(self.input, 1)
        input_row.addWidget(self.send_btn)
        layout.addLayout(input_row)

        self.send_btn.clicked.connect(self._send_current_text)
        self.input.returnPressed.connect(self._send_current_text)

        self.refresh_icons(theme)
        self.append_message(
            "assistant",
            "The AI service is not connected yet. "
            "Connect a backend to sendRequested to receive replies.",
        )

    def _send_current_text(self):
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        self.append_message("user", text)
        self.sendRequested.emit(text)

    def append_message(self, role, text):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)

        avatar = QLabel()
        avatar.setFixedSize(28, 28)
        avatar.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        emoji_name = "emoji-smile" if role == "user" else "emoji-robot"
        avatar.setPixmap(
            JwIconProvider.load(emoji_name, "#FFFFFF", 26).pixmap(26, 26)
        )

        bubble = QLabel(text)
        bubble.setWordWrap(True)
        bubble.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bubble.setMinimumWidth(220)
        bubble.setMaximumWidth(560)
        if role == "user":
            bubble.setObjectName("chat_bubble_user")
            row_layout.addStretch()
            row_layout.addWidget(bubble)
            row_layout.addWidget(avatar, 0, Qt.AlignTop)
        else:
            bubble.setObjectName("chat_bubble_assistant")
            row_layout.addWidget(avatar, 0, Qt.AlignTop)
            row_layout.addWidget(bubble)
            row_layout.addStretch()

        self.message_layout.insertWidget(self.message_layout.count() - 1, row)
        QTimer.singleShot(0, self._scroll_to_bottom)
        return bubble

    def _scroll_to_bottom(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def refresh_icons(self, theme):
        self._theme = theme
        if theme is None:
            return
        self.send_btn.setIcon(
            JwIconProvider.load("send", theme.on_accent, 16)
        )
