# AnalogCAD 作业监控 UI：参考建议与 AI 执行指令

> 2026-12-06 调研整理。目标：在现有 PyQt5 工程中加入「批量作业色块监控」和「流程式作业进度监控」。

## 一、结论先行

有，而且这两类是 Qt 生态里的成熟模式，不需要重新发明：

- **批次色块墙**（你说的"小矩形成功绿、失败红"）属于 Model/View + 自绘 delegate 的经典用法，Qt 官方 Flow Layout / Chip 示例就是它的布局与绘制原型；Jenkins Blue Ocean、GitHub Actions Checks 面板是产品层面的参照。
- **流程式进度监控**分两档：固定阶段的流水线（推荐，Qt Creator 的 Projects/Build Steps 思路）和任意依赖的 DAG 节点图（QGraphicsView 自绘，或 NodeGraphQt / pyqt-node-editor，但它们是 PySide2 生态，与本工程 PyQt5 有冲突，不建议直接引入）。

对 AnalogCAD 而言，**两种应该同时做但分层呈现**：色块墙放在 PEX 页面里看"哪个 corner 挂了"，流程条放在同一页面顶部看"现在处于哪一步"。它们共享同一个作业状态模型，不要做两套状态源。

## 二、专业参考清单（可查证）

| 参考 | 类型 | 可借鉴的点 |
|---|---|---|
| Qt 官方 `FlowLayout` Example（`qtbase/examples/widgets/layouts/flowlayout`） | C++/Qt 官方示例 | 继承 `QLayout`，重写 `addItem / sizeHint / setGeometry / heightForWidth / doLayout`，实现自动换行的块布局。理解"色块墙为什么能自适应宽度"的最佳样本。 |
| Qt 官方 `Chip` Example | C++/Qt 官方示例 | 继承 `QAbstractButton` + 重写 `paintEvent` 自绘圆角状态块，含 hover/pressed 状态与 `QStyleState` 处理。 |
| Qt 官方 Model/View 编程 + `QStyledItemDelegate` | 框架能力 | 大量条目的自绘标准解法：数据放模型，绘制放 delegate，`dataChanged` 局部刷新。 |
| Qt Creator 的 Projects / Build 模式、Tasks 面板 | 成熟 Qt 应用 | 阶段化进度 + 逐项状态图标 + 汇总计数的信息架构。 |
| Spyder、FreeCAD | 成熟 PyQt/PySide 应用 | 长耗时任务用 worker 线程 + 信号回传，GUI 只做展示；日志面板用只读 `QPlainTextEdit` + 增量 tail。 |
| NodeGraphQt、pyqt-node-editor | 开源 PyQt/PySide 节点图框架 | 若将来需要真 DAG：节点颜色编码状态、端口连线表依赖。注意其 PySide2 依赖与本工程 PyQt5 不兼容。 |
| Jenkins Blue Ocean / GitHub Actions Checks | 产品参照 | 高密度色块 + 失败即时可见 + 点击下钻到日志的交互闭环。 |

## 三、范式 A：批次色块网格

### 视觉与交互

- 每个作业一个小方块（建议 18–28px），圆角 2–3px，状态色：排队=主题边框色/透明、运行=warning、成功=success、失败=danger、取消/超时=灰或斜纹。
- 顶部汇总：总数 / 成功 / 失败 / 运行中四个数字 + 一条细进度条 + "只看失败"过滤开关。
- hover 显示 job id、耗时、日志路径；点击打开右侧详情与日志。
- 运行中块可做轻微呼吸/扫光，用 `QTimer` 200–500ms 触发局部 `update()`；不要给几百个块各挂一个动画。

### 实现选型（重要）

**不要为每个作业创建一个 QWidget**（60 个还行，上千就卡）。推荐：

```
QAbstractListModel（或 QAbstractTableModel）
  ├─ 角色：StateRole / ElapsedRole / DetailRole / ToolTipRole
  └─ QListView
       ├─ setViewMode(QListView.IconMode)
       ├─ setGridSize(QSize(26, 26))
       ├─ setMovement(QListView.Static)
       ├─ setResizeMode(QListView.Adjust)   # 自动换行，等价于 FlowLayout 效果
       └─ setItemDelegate(JwJobTileDelegate)  # paintEvent 自绘圆角小方块
```

- 状态更新走模型：worker 发信号 → 主线程批量写入模型 → 一次 `dataChanged(topLeft, bottomRight)`，用 `QTimer` 约 250ms 合并，避免逐条信号风暴。
- 过滤用 `QSortFilterProxyModel` 按 `StateRole` 筛失败项。
- 颜色全部取自 `JwThemeManager` 的 `success / danger / warning` 令牌，禁止在 delegate 里写死 `#00ff00`。
- 自定义控件记得 `setAttribute(Qt.WA_StyledBackground, True)`，否则 QSS 背景不生效。

## 四、范式 B：流程式进度监控

### 固定阶段流水线（推荐先做）

阶段示例：`配置 → 提交作业 → 批处理运行 → 结果收集`。

- 每个阶段一个卡片：状态圆点 + 阶段名 + 一行说明 + 迷你进度条；当前阶段用主题 warning 色描边。
- 点击阶段展开子任务列表（作业名 / 状态 / 耗时 / "查看日志"）。
- 阶段状态由子任务聚合：全成功→成功；任一失败→失败；任一运行→运行；否则待启动。
- 整体进度不是单一百分比，而是"阶段状态 × 每阶段子任务计数"，并明确显示当前卡在哪一步、已用时间。

### 真 DAG（仅当确有依赖图需求）

- 用 `QGraphicsView + QGraphicsScene`，节点自绘为 `QGraphicsItem`，边用 `QGraphicsPathItem`；避免引入 NodeGraphQt（PySide2 依赖冲突）。
- 每个阶段/作业暴露 `progress` 与 `state` 属性，边根据上下游状态改变颜色。

## 五、AnalogCAD 落地要点

### 现状（来自代码调研）

- 入口：`analogCAD.py:164 JwAnalogCadApp`；页面注册在 `analogCAD.py:236 create_workspace()`，`simulation` / `regression` 目前是 `JwComingSoonPage` 占位（`analogCAD.py:368-387`）。
- 唯一批处理执行入口：`vir/pv_rc/pex.py:1791 run_callback()` → `threading.Thread(name="PEX-Worker")`（1847）→ `_worker()`（1821）→ `JwAlsRunPexTest.batch_run()`。
- 现有信号只有粗粒度三个：`pex_run_done(bool, str)`、`pex_log_file_ready(str)`、`pex_result_dirs_ready(list)`（`pex.py:56-58`），**没有逐作业状态回调**。
- 已有可复用件：日志增量 tail（`pex.py:623-625`、`_refresh_log_view()` 699-718）；动态网格增删（`refresh_corner_checkboxes()` 1173-1219）；主题令牌（`theme/theme.py:39-41`）与 `setObjectName + unpolish/polish`（`pex.py:643-651`）；`JwProcessManager`（`func/processManager.py:20`）的 bsub 作业登记与退出清理。
- 关键风险：`vir/pv_rc/pexRunner.py` 和 `func/alsLog.py` **不在源码树里**（内部依赖），`batch_run()` 实现不可见。因此不能假设能改它来发逐作业信号。
- 技术栈：PyQt5 >= 5.15，Python >= 3.8，类中缀 `Jw`，中文注释，QSS 全局样式。

### 状态数据源策略（按优先级）

1. 首选：在 PEX 执行外围加一层适配器，若内部模块能提供逐作业回调就接上（接口预留，不写死）。
2. 务实：**解析日志文件 + 轮询结果目录**。复用现有 `QTimer` tail 机制，用正则把 `submitted / done / failed / exit code` 等行映射为作业状态。
3. 兜底：若日志不含逐作业信息，至少用 `JwProcessManager` 记录的 bsub job id 列表占满 N 个槽位，再从 `bjobs` / 结果目录推断状态。

### 千万不要

- 不要在 `paintEvent` / delegate 里解析日志或访问磁盘。
- 不要从 worker 线程直接操作 QWidget。
- 不要把监控做成 PEX 之外的第二套独立执行逻辑；它应是只读观察者。
- 不要硬编码状态颜色，主题切换时必须跟着变。

## 六、给 AI 的执行指令（可直接复制）

```text
你在 D:\python_workspace\AnalogCAD 工作。这是一个 PyQt5 >= 5.15 / Python >= 3.8 的工程。
任务：新增「作业监控」能力，包含批次色块网格与流程式阶段进度，并与现有 PEX 批处理对接。

【必读上下文】
- 先阅读 analogCAD.py 的 runGUI()/JwAnalogCadApp/create_workspace()，theme/theme.py 的 JwThemeManager，vir/pv_rc/pex.py 的 JwPexPage。
- 关键位置：pex.py:56-58 的信号；pex.py:1791 run_callback；pex.py:1821 _worker；pex.py:1847 threading.Thread；pex.py:623-625 / 699-718 的日志 tail；analogCAD.py:368-387 的 ComingSoon 占位页。
- 注意 vir/pv_rc/pexRunner.py 与 func/alsLog.py 不在仓库中，禁止假设能修改它们的内部实现。

【代码约定】
- 类名 Jw 前缀，方法 snake_case，私有方法 _xxx；文件头 # -*- coding: utf-8 -*-；中文注释；用 # ---- 分节 ---- 分段。
- 颜色只能通过 JwThemeManager 的 success/danger/warning 令牌获取；自定义 QWidget 设置 Qt.WA_StyledBackground。
- 不引入新的第三方依赖，不改 requirements.txt/setup.cfg。

【实现步骤】
1. 新建 widget/jobMonitor.py，定义 JwJobStatus（数据类：job_id, name, state, started_at, finished_at, elapsed, log_path, result_dir, error）与 JwJobModel(QAbstractListModel)。状态枚举：QUEUED / RUNNING / SUCCESS / FAILED / CANCELLED / TIMEOUT。
2. 实现 JwJobTileDelegate(QStyledItemDelegate)：paintEvent 用 QPainter 绘制圆角小方块（20-28px），按状态取主题色；实现 helpEvent 返回 ToolTipRole 文本。
3. 实现 JwJobTileView(QListView)：IconMode + Static + Adjust + setGridSize，挂载 delegate；提供 setModel。禁止逐作业创建 QWidget。
4. 实现 JwStageMonitor(QWidget)：横向阶段卡（配置/提交作业/批处理运行/结果收集），含状态圆点、迷你进度条、展开子任务列表；阶段状态由子任务聚合。
5. 实现 JwJobMonitorPage(QWidget)：顶部 JwStageMonitor，中部 JwJobTileView，右侧详情面板（复用 pex.py 的 QPlainTextEdit 日志视图模式），顶部汇总数字与进度条，提供"只看失败"过滤（QSortFilterProxyModel）。
6. 实现 JwJobStatusSource(QObject)：只读适配层，用 QTimer（250ms）增量读取 pex 日志并正则解析作业状态，同时轮询结果目录；对外信号 job_status_changed(str, str, dict) 与 batch_summary_changed(dict)。所有解析在 worker/QObject 内完成，只通过信号把结果送到主线程。为将来接入内部逐作业回调预留 adopt_external_callback() 接口。
7. 在 analogCAD.py 的 create_workspace() 中把 simulation 或 regression 的 JwComingSoonPage 替换为 JwJobMonitorPage，并把 pex 的日志路径/结果目录信号接给 JwJobStatusSource。不要改动 pex.py 的执行流程与按钮行为。
8. 新建 scripts/demo_job_monitor.py：独立窗口，用 QTimer 注入 60 个假作业的状态变化（含成功、失败、运行中、排队），便于无 LSF 环境验收。

【验收标准】
- 60 个假作业能自动换行成网格，成功绿/失败红/运行琥珀/排队灰，颜色随主题切换变化。
- 点击色块显示详情，失败项可跳转日志路径；"只看失败"过滤生效。
- 阶段条正确反映当前阶段与 41/60 这类计数；所有 UI 更新都在主线程，通过信号驱动。
- 连续 5 分钟状态刷新不卡顿、不内存泄漏；paintEvent 内无任何 I/O。
- 原 PEX 运行、停止、日志查看行为保持不变。

【禁止】
- 不要引入 NodeGraphQt / PySide 依赖，不要改依赖文件。
- 不要硬编码状态颜色，不要在工作线程里操作 QWidget。
- 不要重写或绕过 JwAlsRunPexTest；监控层必须是只读观察者。
- 不要删除或修改 theme/、widget/sideBar.py、func/processManager.py 的既有行为。

完成后说明：新增/修改了哪些文件、如何运行 demo、以及日志正则需要按真实日志格式调整的位置。
```

## 七、如果只想先做最小闭环

按上面指令的第 1–3、8 步做：一个 `QListView` + delegate + 60 个假作业的 demo。半小时左右就能看到"色块逐个变绿、偶尔变红"的效果，再决定是否接真实日志。流程条可以第二阶段加。
