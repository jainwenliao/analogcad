# -*- coding: utf-8 -*-
from pathlib import Path

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QIcon, QPainter, QPixmap


class JwIconProvider:
    """从项目 icon 目录加载 SVG，并按当前主题颜色着色。"""

    ICON_DIR = Path(__file__).resolve().parent.parent / "icon"

    @classmethod
    def load(cls, name, color="#5B6B7C", size=18):
        path = cls.ICON_DIR / ("%s.svg" % name)
        if not path.is_file():
            return QIcon()

        svg_text = path.read_text(encoding="utf-8").replace("currentColor", color)
        try:
            from PyQt5.QtSvg import QSvgRenderer
        except ImportError:
            return QIcon()

        renderer = QSvgRenderer(svg_text.encode("utf-8"))
        if not renderer.isValid():
            return QIcon()

        ratio = 2
        pixmap = QPixmap(size * ratio, size * ratio)
        pixmap.fill(Qt.transparent)
        pixmap.setDevicePixelRatio(ratio)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        return QIcon(pixmap)

    @classmethod
    def names(cls):
        return sorted(path.stem for path in cls.ICON_DIR.glob("*.svg"))
