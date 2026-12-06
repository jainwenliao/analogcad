# AnalogCAD

基于 PyQt5 的模拟电路 CAD 辅助工具，包含 PEX 流程、任务监控、日志查看和 README 预览等功能。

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

`icon/` 根目录下包含 `emoji-nature-*.png` 与 `emoji-fruit-*.png` 两组彩色 Emoji 图标，
`icon/emoji/` 中保留按网站 slug 命名的版本及 `manifest.json` 映射。
可通过 `scripts/download_haoemoji_icons.py` 重新生成；许可证见 `icon/twemoji-LICENSE.txt`。

## 示例脚本

`scripts/demo_job_monitor.py` 可用于预览任务监控组件：

```bash
python scripts/demo_job_monitor.py
```

更多说明见 `docs/job_monitor_ai_brief.md`。

## 可选依赖

如果需要连接 Virtuoso / skillbridge，请安装：

```bash
pip install ".[virtuoso]"
```

`pyAether` 为环境内部依赖，不包含在 PyPI 中，需要单独配置。
