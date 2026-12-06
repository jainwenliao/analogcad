# -*- coding: utf-8 -*-
"""可复用的 README 展示组件：把 Markdown / HTML / 文本渲染成网页形式。

设计要点：
- 使用 Qt 自带的 ``QTextBrowser`` 作为内嵌浏览器，不引入额外依赖；
- 内置轻量 Markdown 渲染器，支持 README 中最常见的标题、列表、表格、
  代码块、引用、链接与图片；
- 正文颜色不写死，交给主题 QSS 控制的调色板，因此切换主题时依然可读；
- 代码块、引用、表头等装饰使用半透明灰色，浅色与深色主题下都适用。

典型用法::

    view = JwReadmeView("/path/to/README.md", parent)
    view.load("/path/to/another.md")     # 重新加载
    view.set_markdown("# 标题\\n正文")    # 直接展示字符串

也可以只复用渲染器::

    html = JwMarkdownRenderer.to_document(markdown_text)
"""

import os
import re

from PyQt5.QtCore import QUrl
from PyQt5.QtGui import QDesktopServices, QTextCursor
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


class JwMarkdownRenderer:
    """把 Markdown 文本转换为适合 ``QTextBrowser`` 的 HTML 文档。"""

    FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w+#.-]*)\s*$")
    HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
    HR_RE = re.compile(r"^\s{0,3}([-*_])(?:\s*\1){2,}\s*$")
    LIST_RE = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$")
    QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")
    TABLE_SEP_RE = re.compile(
        r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$"
    )
    TASK_RE = re.compile(r"^\[([ xX])\]\s+(.*)$")
    INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
    IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
    LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
    AUTO_LINK_RE = re.compile(r"&lt;(https?://[^&\s]+)&gt;")
    BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
    BOLD_ALT_RE = re.compile(r"__(.+?)__")
    STRIKE_RE = re.compile(r"~~(.+?)~~")
    ITALIC_RE = re.compile(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])")

    DOCUMENT_CSS = """
        body {
            font-family: 'Noto Sans CJK SC', 'WenQuanYi Micro Hei',
                         'Microsoft YaHei', 'DejaVu Sans', sans-serif;
            font-size: 12px;
            margin: 10px 14px;
        }
        h1 { font-size: 22px; margin: 16px 0 8px 0; }
        h2 { font-size: 18px; margin: 14px 0 8px 0; }
        h3 { font-size: 15px; margin: 12px 0 6px 0; }
        h4, h5, h6 { font-size: 13px; margin: 10px 0 6px 0; }
        p { margin: 6px 0; }
        ul, ol { margin: 6px 0 6px 26px; }
        li { margin: 2px 0; }
        pre {
            font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace;
            font-size: 11px;
            background-color: rgba(127, 127, 127, 0.15);
            margin: 8px 0;
        }
        code {
            font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace;
            font-size: 11px;
            background-color: rgba(127, 127, 127, 0.18);
        }
        pre code { background-color: transparent; }
        blockquote {
            background-color: rgba(127, 127, 127, 0.10);
            margin: 8px 20px;
        }
        table { margin: 8px 0; }
        th, td { padding: 4px 8px; }
        hr { margin: 12px 0; }
    """

    @classmethod
    def to_document(cls, text):
        """把 Markdown 文本渲染为完整的 HTML 文档。"""
        return cls.document(cls.to_html(text))

    @classmethod
    def document(cls, body_html, extra_css=""):
        """给 HTML 片段套上统一样式，返回完整文档。"""
        return (
            "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
            "<style>%s%s</style></head><body>%s</body></html>"
            % (cls.DOCUMENT_CSS, extra_css or "", body_html or "")
        )

    @classmethod
    def plain_document(cls, text):
        """把纯文本按等宽字体原样展示，保留原有换行与缩进。"""
        return cls.document(
            "<pre style=\"background-color: transparent;\">%s</pre>"
            % cls._escape(text or "")
        )

    @classmethod
    def to_html(cls, text):
        """把 Markdown 文本渲染为 HTML 片段（不含 html/head/body）。"""
        lines = (text or "").replace("\r\n", "\n").replace("\r", "\n")
        lines = lines.split("\n")
        blocks, _ = cls._render_blocks(lines, 0, len(lines))
        return "\n".join(blocks)

    # ------------------------------------------------------------------
    # 块级解析
    # ------------------------------------------------------------------
    @classmethod
    def _render_blocks(cls, lines, index, total):
        blocks = []
        while index < total:
            line = lines[index]
            if not line.strip():
                index += 1
                continue

            fence = cls.FENCE_RE.match(line)
            if fence:
                block, index = cls._render_fence(lines, index, total, fence)
                blocks.append(block)
                continue

            heading = cls.HEADING_RE.match(line)
            if heading:
                level = len(heading.group(1))
                blocks.append(
                    "<h%d>%s</h%d>"
                    % (level, cls._inline(heading.group(2)), level)
                )
                index += 1
                continue

            if cls.HR_RE.match(line):
                blocks.append("<hr/>")
                index += 1
                continue

            if cls.QUOTE_RE.match(line):
                block, index = cls._render_quote(lines, index, total)
                blocks.append(block)
                continue

            if cls.LIST_RE.match(line):
                block, index = cls._render_list(lines, index, total)
                blocks.append(block)
                continue

            if cls._is_table_start(lines, index, total):
                block, index = cls._render_table(lines, index, total)
                blocks.append(block)
                continue

            block, index = cls._render_paragraph(lines, index, total)
            blocks.append(block)
        return blocks, index

    @classmethod
    def _render_fence(cls, lines, index, total, fence):
        marker = fence.group(1)
        language = fence.group(2)
        index += 1
        code_lines = []
        while index < total:
            closing = cls.FENCE_RE.match(lines[index])
            if closing and closing.group(1)[0] == marker[0]:
                index += 1
                break
            code_lines.append(lines[index])
            index += 1
        language_attr = (
            " class=\"language-%s\"" % cls._escape_attr(language)
            if language
            else ""
        )
        return (
            "<pre><code%s>%s</code></pre>"
            % (language_attr, cls._escape("\n".join(code_lines)))
        ), index

    @classmethod
    def _render_quote(cls, lines, index, total):
        inner = []
        while index < total:
            match = cls.QUOTE_RE.match(lines[index])
            if not match:
                break
            inner.append(match.group(1))
            index += 1
        blocks, _ = cls._render_blocks(inner, 0, len(inner))
        return "<blockquote>%s</blockquote>" % "".join(blocks), index

    @classmethod
    def _render_list(cls, lines, index, total, base_indent=None):
        first = cls.LIST_RE.match(lines[index])
        indent = len(first.group(1).expandtabs(4))
        if base_indent is None:
            base_indent = indent
        ordered = first.group(2)[0].isdigit()
        tag = "ol" if ordered else "ul"
        items = []

        while index < total:
            match = cls.LIST_RE.match(lines[index])
            if not match:
                if not lines[index].strip():
                    lookahead = index
                    while lookahead < total and not lines[lookahead].strip():
                        lookahead += 1
                    following = (
                        cls.LIST_RE.match(lines[lookahead])
                        if lookahead < total
                        else None
                    )
                    same_type = (
                        following
                        and following.group(2)[0].isdigit() == ordered
                    )
                    if same_type and len(
                        following.group(1).expandtabs(4)
                    ) >= base_indent:
                        index = lookahead
                        continue
                break

            current_indent = len(match.group(1).expandtabs(4))
            if current_indent < base_indent:
                break
            if current_indent > base_indent:
                nested, index = cls._render_list(
                    lines, index, total, current_indent
                )
                if items:
                    # 嵌套列表必须放在上一个 <li> 内部，而不是同级。
                    items[-1] = (
                        items[-1][: -len("</li>")] + nested + "</li>"
                    )
                else:
                    items.append(nested)
                continue

            content = match.group(3).strip()
            task = cls.TASK_RE.match(content)
            if task:
                box = "☑" if task.group(1).lower() == "x" else "☐"
                content = "%s %s" % (box, task.group(2))

            index += 1
            continuation = []
            while index < total:
                line = lines[index]
                if not line.strip() or cls.LIST_RE.match(line):
                    break
                line_indent = len(line) - len(line.lstrip())
                if line_indent <= base_indent:
                    break
                continuation.append(line.strip())
                index += 1

            text = " ".join([content] + continuation)
            items.append("<li>%s</li>" % cls._inline(text))

        return "<%s>%s</%s>" % (tag, "".join(items), tag), index

    @classmethod
    def _is_table_start(cls, lines, index, total):
        return (
            index + 1 < total
            and "|" in lines[index]
            and bool(cls.TABLE_SEP_RE.match(lines[index + 1]))
        )

    @classmethod
    def _render_table(cls, lines, index, total):
        header = cls._split_table_row(lines[index])
        separators = cls._split_table_row(lines[index + 1])
        aligns = []
        for separator in separators:
            left = separator.startswith(":")
            right = separator.endswith(":")
            if left and right:
                aligns.append("center")
            elif right:
                aligns.append("right")
            else:
                aligns.append("left")

        def cell(tag, text, column):
            align = aligns[column] if column < len(aligns) else "left"
            return "<%s align=\"%s\">%s</%s>" % (
                tag,
                align,
                cls._inline(text),
                tag,
            )

        rows = [
            "<tr>%s</tr>"
            % "".join(cell("th", text, column)
                      for column, text in enumerate(header))
        ]
        index += 2
        while index < total and "|" in lines[index] and lines[index].strip():
            cells = cls._split_table_row(lines[index])
            rows.append(
                "<tr>%s</tr>"
                % "".join(cell("td", text, column)
                          for column, text in enumerate(cells))
            )
            index += 1
        return (
            "<table border=\"1\" cellspacing=\"0\" cellpadding=\"4\">"
            "<thead>%s</thead><tbody>%s</tbody></table>"
            % (rows[0], "".join(rows[1:]))
        ), index

    @staticmethod
    def _split_table_row(line):
        text = line.strip()
        if text.startswith("|"):
            text = text[1:]
        if text.endswith("|"):
            text = text[:-1]
        return [cell.strip() for cell in text.split("|")]

    @classmethod
    def _render_paragraph(cls, lines, index, total):
        parts = []
        previous = ""
        while index < total:
            line = lines[index]
            if not line.strip():
                break
            if parts and cls._is_block_start(lines, index, total):
                break
            if parts:
                parts.append("<br>" if previous.endswith("  ") else " ")
            parts.append(cls._inline(line.strip()))
            previous = line
            index += 1
        return "<p>%s</p>" % "".join(parts), index

    @classmethod
    def _is_block_start(cls, lines, index, total):
        line = lines[index]
        if (
            cls.FENCE_RE.match(line)
            or cls.HEADING_RE.match(line)
            or cls.HR_RE.match(line)
            or cls.QUOTE_RE.match(line)
            or cls.LIST_RE.match(line)
        ):
            return True
        return cls._is_table_start(lines, index, total)

    # ------------------------------------------------------------------
    # 行内解析
    # ------------------------------------------------------------------
    @classmethod
    def _inline(cls, text):
        placeholders = {}

        def stash(html):
            key = "\x00%d\x00" % len(placeholders)
            placeholders[key] = html
            return key

        text = cls.INLINE_CODE_RE.sub(
            lambda match: stash(
                "<code>%s</code>" % cls._escape(match.group(1).strip())
            ),
            text,
        )
        text = cls._escape(text)

        text = cls.IMAGE_RE.sub(
            lambda match: stash(
                "<img src=\"%s\" alt=\"%s\"/>"
                % (
                    cls._escape_attr(match.group(2)),
                    cls._escape_attr(match.group(1)),
                )
            ),
            text,
        )
        text = cls.LINK_RE.sub(
            lambda match: "<a href=\"%s\">%s</a>"
            % (cls._escape_attr(match.group(2)), match.group(1)),
            text,
        )
        text = cls.AUTO_LINK_RE.sub(
            lambda match: "<a href=\"%s\">%s</a>"
            % (match.group(1), match.group(1)),
            text,
        )
        text = cls.BOLD_RE.sub(r"<b>\1</b>", text)
        text = cls.BOLD_ALT_RE.sub(r"<b>\1</b>", text)
        text = cls.STRIKE_RE.sub(r"<s>\1</s>", text)
        text = cls.ITALIC_RE.sub(r"<i>\1</i>", text)

        for key, html in placeholders.items():
            text = text.replace(key, html)
        return text

    @staticmethod
    def _escape(text):
        return (
            (text or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    @classmethod
    def _escape_attr(cls, text):
        return cls._escape(text).replace("\"", "&quot;")


class JwReadmeView(QWidget):
    """可直接嵌入任意页面的 README 展示控件。

    支持 Markdown、HTML 与纯文本；路径、重载按钮和浏览器视图都由控件
    自己维护，因此各功能只需传入 README 文件即可复用。
    """

    MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdown", ".mkd"}
    HTML_SUFFIXES = {".html", ".htm"}

    def __init__(self, path=None, parent=None, show_toolbar=True):
        super().__init__(parent)
        self.setObjectName("readmeViewWidget")

        self._path = ""
        self._raw_text = ""
        self._kind = "text"
        self._base_dir = ""
        self._source_label = "Built-in README"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.path_editor = None
        self.btn_reload = None
        self.btn_open = None
        if show_toolbar:
            toolbar = QHBoxLayout()
            toolbar.setSpacing(8)
            self.path_editor = QLineEdit()
            self.path_editor.setObjectName("readmePathEditor")
            self.path_editor.setReadOnly(True)
            self.path_editor.setText("Not loaded")
            self.path_editor.setCursorPosition(0)
            self.path_editor.setMinimumWidth(200)
            self.path_editor.setSizePolicy(
                QSizePolicy.Expanding, QSizePolicy.Fixed
            )
            self.btn_reload = QPushButton("Reload")
            self.btn_reload.clicked.connect(self.reload)
            self.btn_open = QPushButton("Open Source")
            self.btn_open.clicked.connect(self.open_source)
            toolbar.addWidget(self.path_editor, 1)
            toolbar.addWidget(self.btn_reload)
            toolbar.addWidget(self.btn_open)
            layout.addLayout(toolbar)
            self._update_path_editor()

        self.browser = QTextBrowser()
        self.browser.setObjectName("readmeView")
        self.browser.setOpenExternalLinks(True)
        self.browser.setOpenLinks(True)
        layout.addWidget(self.browser, 1)

        if path:
            self.load(path)

    # ------------------------------------------------------------------
    # 对外接口
    # ------------------------------------------------------------------
    @property
    def source_path(self):
        return self._path

    def load(self, path):
        """加载 README 文件，按扩展名选择 Markdown、HTML 或纯文本渲染。"""
        self._path = os.path.abspath(os.path.expanduser(path)) if path else ""
        self._base_dir = os.path.dirname(self._path)
        self._update_path_editor()

        if not self._path:
            self.set_plain_text("")
            return
        suffix = os.path.splitext(self._path)[1].lower()
        if suffix in self.MARKDOWN_SUFFIXES:
            self._kind = "markdown"
        elif suffix in self.HTML_SUFFIXES:
            self._kind = "html"
        else:
            self._kind = "text"

        try:
            with open(self._path, "r", encoding="utf-8",
                      errors="replace") as handle:
                self._raw_text = handle.read()
        except OSError as error:
            self._kind = "html"
            self._raw_text = str(error)
            self.browser.setHtml(
                JwMarkdownRenderer.document(
                    "<p>无法读取 README：%s</p><p>%s</p>"
                    % (JwMarkdownRenderer._escape(self._path),
                       JwMarkdownRenderer._escape(str(error)))
                )
            )
            return
        self.render()

    def set_markdown(self, text, base_dir=None, source_label=None):
        """直接展示 Markdown 字符串；base_dir 用于解析相对图片路径。"""
        self._path = ""
        if source_label is not None:
            self._source_label = source_label
        self._kind = "markdown"
        self._raw_text = text or ""
        self._base_dir = base_dir or ""
        self._update_path_editor()
        self.render()

    def set_html(self, html, base_dir=None, source_label=None):
        """直接展示 HTML 字符串。"""
        self._path = ""
        if source_label is not None:
            self._source_label = source_label
        self._kind = "html"
        self._raw_text = html or ""
        self._base_dir = base_dir or ""
        self._update_path_editor()
        self.render()

    def set_plain_text(self, text, base_dir=None, source_label=None):
        """直接展示纯文本，保留换行与缩进。"""
        self._path = ""
        if source_label is not None:
            self._source_label = source_label
        self._kind = "text"
        self._raw_text = text or ""
        self._base_dir = base_dir or ""
        self._update_path_editor()
        self.render()

    def render(self):
        """按当前内容类型重新渲染页面。"""
        if self._kind == "markdown":
            html = JwMarkdownRenderer.to_document(self._raw_text)
        elif self._kind == "text":
            html = JwMarkdownRenderer.plain_document(self._raw_text)
        else:
            if "<html" in self._raw_text.lower():
                html = self._raw_text
            else:
                html = JwMarkdownRenderer.document(self._raw_text)

        base_url = (
            QUrl.fromLocalFile(self._base_dir + os.sep)
            if self._base_dir
            else QUrl()
        )
        self.browser.document().setBaseUrl(base_url)
        self.browser.setHtml(html)
        self.browser.document().setBaseUrl(base_url)
        self.browser.moveCursor(QTextCursor.Start)

    def reload(self):
        """重新读取当前文件。"""
        if self._path:
            self.load(self._path)
        else:
            self.render()

    def open_source(self):
        """用系统默认程序打开 README 源文件。"""
        if self._path and os.path.isfile(self._path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._path))
        else:
            QMessageBox.information(
                self, "Info", "README file is not available."
            )

    def _update_path_editor(self):
        if self.path_editor is None:
            return
        display = self._path or self._source_label or "Not loaded"
        self.path_editor.setText(display)
        self.path_editor.setToolTip(display)
        self.path_editor.setCursorPosition(0)
        if self.btn_open is not None:
            self.btn_open.setEnabled(
                bool(self._path) and os.path.isfile(self._path)
            )
