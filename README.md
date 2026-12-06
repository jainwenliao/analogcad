# AnalogCAD

基于 PyQt5 的模拟电路 CAD 辅助工具。

## 安装

```bash
pip install .
```

开发模式安装：

```bash
pip install -e .
```

## 运行

安装后可通过命令启动：

```bash
analogcad
```

也可以直接运行源码：

```bash
python analogCAD.py
```

## 表情图标

`icon/emoji/` 中存放从 haoemoji.com 整理的动物与自然、水果彩色 Emoji 图标（PNG），
以及对应的 `manifest.json` 名称映射。可通过 `scripts/download_haoemoji_icons.py` 重新生成。

## 可选依赖

如果需要连接 Virtuoso / skillbridge，请安装：

```bash
pip install ".[virtuoso]"
```

`pyAether` 为环境内部依赖，不包含在 PyPI 中，需要单独配置。
