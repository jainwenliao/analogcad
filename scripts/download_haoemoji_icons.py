# -*- coding: utf-8 -*-
"""从 haoemoji.com 的已抓取页面生成彩色 Emoji PNG 图标。

依赖：Windows 上的 Microsoft Edge（无头模式）与 Pillow。
"""
import html
import json
import math
import re
import subprocess
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(r"D:\python_workspace\AnalogCAD")
PAGES = [
    ("animals-nature", "https://www.haoemoji.com/category/animals-nature/"),
    ("food-fruit", "https://www.haoemoji.com/category/food-drink/food-fruit/"),
]
OUT_DIR = ROOT / "icon" / "emoji"
GRID_HTML = ROOT / ".tmp_emoji_grid.html"
SHOT = ROOT / ".tmp_emoji_grid.png"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

CELL = 128
COLS = 10
FONT_SIZE = 80

ITEM_RE = re.compile(
    r'<a href="/emoji/([^"]+)" class="emoji-item" title="([^"]*)">'
    r"<!--\[--><span class=\"emoji-char\">(.*?)</span>"
)


def load_items():
    items = []
    seen = set()
    for category, url in PAGES:
        request = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read().decode("utf-8")
        for slug, name, char in ITEM_RE.findall(text):
            if slug in seen:
                continue
            seen.add(slug)
            items.append(
                {
                    "slug": slug,
                    "name": name,
                    "emoji": char,
                    "category": category,
                }
            )
    return items


def build_html(items):
    rows = math.ceil(len(items) / COLS)
    cells = "".join(
        '<div class="cell">%s</div>' % html.escape(item["emoji"])
        for item in items
    )
    document = (
        '<!doctype html><meta charset="utf-8">'
        "<style>"
        "html,body{margin:0;padding:0;background:transparent;}"
        ".grid{display:grid;grid-template-columns:repeat(%d,%dpx);}"
        ".cell{width:%dpx;height:%dpx;display:flex;"
        "align-items:center;justify-content:center;"
        "font-family:'Segoe UI Emoji','Apple Color Emoji','Noto Color Emoji';"
        "font-size:%dpx;line-height:1;}"
        "</style>"
        '<div class="grid">%s</div>'
    ) % (COLS, CELL, CELL, CELL, FONT_SIZE, cells)
    GRID_HTML.write_text(document, encoding="utf-8")
    return rows


def render(rows):
    cmd = [
        str(EDGE),
        "--headless",
        "--disable-gpu",
        "--hide-scrollbars",
        "--force-device-scale-factor=1",
        "--default-background-color=00000000",
        "--window-size=%d,%d" % (COLS * CELL, rows * CELL),
        "--screenshot=%s" % SHOT,
        GRID_HTML.as_uri(),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or not SHOT.exists():
        raise RuntimeError("Edge screenshot failed: %s" % result.stderr[-1000:])


def crop(items):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sheet = Image.open(str(SHOT)).convert("RGBA")
    for index, item in enumerate(items):
        x = (index % COLS) * CELL
        y = (index // COLS) * CELL
        cell = sheet.crop((x, y, x + CELL, y + CELL))
        cell.save(str(OUT_DIR / (item["slug"] + ".png")))


def main():
    items = load_items()
    rows = build_html(items)
    render(rows)
    crop(items)
    manifest = [
        {
            "slug": item["slug"],
            "name": item["name"],
            "emoji": item["emoji"],
            "category": item["category"],
            "file": "emoji/%s.png" % item["slug"],
        }
        for item in items
    ]
    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("generated %d emoji icons in %s" % (len(items), OUT_DIR))


if __name__ == "__main__":
    main()
