# -*- coding: utf-8 -*-
"""作业监控 Demo：无 LSF 环境下验收色块网格 / 阶段进度 / 日志解析。

两种用法：
  python scripts/demo_job_monitor.py            # 可视化窗口，QTimer 注入 60 个假作业
  python scripts/demo_job_monitor.py --selftest  # 离屏断言（回调注入 + 假日志解析 + 主题切换）

监控层是只读观察者：本 demo 仅通过 adopt_external_callback 或 watch_log 喂数据，
不在工作线程操作 QWidget；颜色一律来自 JwThemeManager 令牌。
"""

import os
import random
import sys
import tempfile

# 让脚本无论从哪个目录启动都能 import 仓库内模块。
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from theme.theme import JwThemeManager
from widget.jobMonitor import JwJobMonitor, JwJobState


# ---- 假作业配置 ----
TOTAL_JOBS = 60
# 预定结局：40 成功 / 10 失败 / 4 超时 / 2 取消 / 4 一直运行（保持阶段停留在 run）。
_OUTCOMES = (
    [JwJobState.SUCCESS] * 40
    + [JwJobState.FAILED] * 10
    + [JwJobState.TIMEOUT] * 4
    + [JwJobState.CANCELLED] * 2
    + [JwJobState.RUNNING] * 4
)
_FAILED_COUNT = 10 + 4 + 2  # FAILED_STATES 用于“只看失败”过滤


def _build_jobs():
    """返回 [(name, outcome, duration_ticks), ...]，duration 为 None 表示不结束。"""
    rng = random.Random(20261206)
    jobs = []
    for i in range(TOTAL_JOBS):
        outcome = _OUTCOMES[i]
        if outcome == JwJobState.RUNNING:
            duration = None  # 一直运行，用于验证 elapsed 持续刷新
        else:
            duration = rng.randint(3, 10)
        jobs.append(("job_%03d" % i, outcome, duration))
    return jobs


# ====================================================================
# 可视化 demo
# ====================================================================
class DemoWindow(QWidget):
    def __init__(self, theme_manager):
        super().__init__()
        self.setWindowTitle("作业监控 Demo（无 LSF 环境，60 个假作业）")
        self.resize(1100, 720)
        self._tm = theme_manager
        self._jobs = _build_jobs()
        self._tmp_root = tempfile.mkdtemp(prefix="jobmon_demo_")

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # ---- 控制条 ----
        bar = QHBoxLayout()
        self.status_label = QLabel("就绪：点击“开始注入”")
        self.btn_inject = QPushButton("开始注入")
        self.btn_inject.clicked.connect(self._start_injection)
        self.btn_reset = QPushButton("重置")
        self.btn_reset.clicked.connect(self._reset)
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(self._tm.theme_names())
        self.theme_combo.setCurrentText(self._tm.current_theme)
        self.theme_combo.currentTextChanged.connect(self._tm.apply)
        bar.addWidget(self.status_label, 1)
        bar.addWidget(self.btn_inject)
        bar.addWidget(self.btn_reset)
        bar.addWidget(QLabel("主题"))
        bar.addWidget(self.theme_combo)
        root.addLayout(bar)

        # ---- 监控组件（与 PEX Log 标签里嵌入的是同一个组件） ----
        self.monitor = JwJobMonitor(self)
        root.addWidget(self.monitor, 1)

        self._push = self.monitor.source.adopt_external_callback()
        self._inject_timer = QTimer(self)
        self._inject_timer.setInterval(130)
        self._inject_timer.timeout.connect(self._tick)
        self._sim = None

    # ---- 注入控制 ----
    def _reset(self):
        self._inject_timer.stop()
        self._sim = None
        # watch_log("") 会触发 source 重置并清空模型。
        self.monitor.watch_log("")
        self.status_label.setText("已重置")

    def _start_injection(self):
        self._reset()
        # 预创建每个作业的假日志文件，便于详情“打开日志”可用。
        for name, outcome, _ in self._jobs:
            job_dir = os.path.join(self._tmp_root, name)
            os.makedirs(job_dir, exist_ok=True)
            log_path = os.path.join(job_dir, "run.log")
            with open(log_path, "w", encoding="utf-8") as f:
                if outcome == JwJobState.FAILED:
                    f.write("[ERROR] extraction failed: rc=1\n")
                else:
                    f.write("[INFO] %s running\n" % name)
        self._sim = {
            "queued": list(range(TOTAL_JOBS)),
            "running": {},  # idx -> remaining ticks
            "done": 0,
        }
        # 先把全部作业以 QUEUED 推入，模型立即出现 60 个灰色块。
        for idx, (name, _outcome, _dur) in enumerate(self._jobs):
            self._push(
                name,
                name=name,
                state=JwJobState.QUEUED,
                log_path=os.path.join(self._tmp_root, name, "run.log"),
                result_dir=os.path.join(self._tmp_root, name),
            )
        self.monitor.source._poll()  # 立即排空，避免等 250ms
        self.status_label.setText("注入中：0/%d" % TOTAL_JOBS)
        self._inject_timer.start()

    def _tick(self):
        sim = self._sim
        if sim is None:
            return
        # 并发上限 8：排队 → 运行
        while len(sim["running"]) < 8 and sim["queued"]:
            idx = sim["queued"].pop(0)
            name, outcome, duration = self._jobs[idx]
            self._push(name, name=name, state=JwJobState.RUNNING)
            sim["running"][idx] = 10**6 if duration is None else duration
        # 运行中的作业倒计时，到点转终态
        finished = []
        for idx, remaining in list(sim["running"].items()):
            if remaining <= 1:
                name, outcome, _dur = self._jobs[idx]
                info = {}
                if outcome == JwJobState.FAILED:
                    info["error"] = "%s 提取失败 (ret=1)" % name
                elif outcome == JwJobState.TIMEOUT:
                    info["error"] = "%s 执行超时" % name
                self._push(name, state=outcome, **info)
                finished.append(idx)
                sim["done"] += 1
            else:
                sim["running"][idx] = remaining - 1
        for idx in finished:
            sim["running"].pop(idx, None)
        self.monitor.source._poll()  # 立即排空，界面即时刷新
        self.status_label.setText(
            "注入中：已完成 %d/%d（运行 %d，排队 %d）"
            % (sim["done"], TOTAL_JOBS, len(sim["running"]), len(sim["queued"]))
        )
        # 全部非永久运行的作业都结束后，停止注入（永久运行的 4 个保持 RUNNING）。
        if not sim["queued"] and all(
            self._jobs[idx][2] is None for idx in sim["running"]
        ):
            self._inject_timer.stop()
            self.status_label.setText(
                "注入完成：%d/%d，剩余 %d 个持续运行（elapsed 会持续刷新）"
                % (sim["done"], TOTAL_JOBS, len(sim["running"]))
            )


def run_visual():
    app = QApplication(sys.argv)
    app.setApplicationName("JobMonitorDemo")
    tm = JwThemeManager()
    tm.apply("aurora")  # 深色主题，色块对比明显
    app.theme_manager = tm
    win = DemoWindow(tm)
    win.show()
    # 启动后自动开始注入，便于直接验收。
    QTimer.singleShot(300, win._start_injection)
    sys.exit(app.exec_())


# ====================================================================
# 离屏自检测试（无显示器也可跑，CI 友好）
# ====================================================================
def _write_fake_pex_log(path):
    """按 jobMonitor.py 中 RE_* 正则可识别的格式写一份假日志。"""
    base = os.path.dirname(path)
    lines = [
        "[INFO] Log file: %s" % path,
        "==================== Start PEX Batch Run ====================",
        "[INFO] Batch started at 2026-12-06 10:00:00",
        "Total jobs: 4",
        "[Run 1/4]: Begin %s/job_000/run.csh" % base,
        "[Run 2/4]: Begin %s/job_001/run.csh" % base,
        "[Done 1/4]: OK %s/job_000/run.csh" % base,
        "[Done 2/4]: FAIL %s/job_001/run.csh (ret=1)" % base,
        "  |- Error log: %s/job_001/error.log" % base,
        "  |- Stdout log: %s/job_001/stdout.log" % base,
        "Job <12345>",
        "[Run 3/4]: Begin %s/job_002/run.csh" % base,
        "[Done 3/4]: STOP %s/job_002/run.csh" % base,
        "[Run 4/4]: Begin %s/job_003/run.csh" % base,
        "[INFO] Batch finished at 2026-12-06 10:05:00",
    ]
    # 让 Stdout log 分支命中（需要文件真实存在）。
    os.makedirs(os.path.join(base, "job_001"), exist_ok=True)
    open(os.path.join(base, "job_001", "stdout.log"), "w").close()
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def run_selftest():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    tm = JwThemeManager()
    tm.apply("catppuccin")
    app.theme_manager = tm

    monitor = JwJobMonitor()
    push = monitor.source.adopt_external_callback()
    failures = []

    def check(cond, msg):
        if not cond:
            failures.append(msg)
            print("FAIL:", msg)
        else:
            print("ok  :", msg)

    # ---- 1. 回调注入：60 个作业 ----
    monitor.watch_log("")  # 重置
    jobs = _build_jobs()
    for idx, (name, outcome, _dur) in enumerate(jobs):
        push(name, name=name, state=JwJobState.QUEUED)
    monitor.source._poll()
    check(monitor.model.rowCount() == TOTAL_JOBS, "注入后模型有 %d 个作业" % TOTAL_JOBS)

    # 推进状态：非运行结局 → 终态；永久运行的 4 个 → RUNNING（用于验证 elapsed）
    for idx, (name, outcome, _dur) in enumerate(jobs):
        if outcome == JwJobState.RUNNING:
            push(name, state=JwJobState.RUNNING)
        else:
            push(name, state=outcome, error="boom" if outcome == JwJobState.FAILED else "")
    monitor.source._poll()
    counts = monitor.model.counts()
    check(counts.get(JwJobState.SUCCESS, 0) == 40, "成功 40")
    check(counts.get(JwJobState.FAILED, 0) == 10, "失败 10")
    check(counts.get(JwJobState.TIMEOUT, 0) == 4, "超时 4")
    check(counts.get(JwJobState.CANCELLED, 0) == 2, "取消 2")
    check(counts.get(JwJobState.RUNNING, 0) == 4, "运行中 4（永久）")

    # ---- 2. “只看失败”过滤 ----
    monitor.proxy.set_show_failed_only(True)
    monitor.source._poll()
    check(monitor.proxy.rowCount() == _FAILED_COUNT, "只看失败过滤后 %d 行" % _FAILED_COUNT)
    monitor.proxy.set_show_failed_only(False)
    monitor.source._poll()
    check(monitor.proxy.rowCount() == TOTAL_JOBS, "关闭过滤后恢复 %d 行" % TOTAL_JOBS)

    # ---- 3. 点击失败色块 → 详情显示错误 ----
    failed_job = monitor.model.job_by_id("job_040")  # 第 41 个（index 40）是首个失败
    check(failed_job is not None and failed_job.state == JwJobState.FAILED, "能取到失败作业 job_040")
    if failed_job is not None:
        monitor._show_job_detail(failed_job)
        check("boom" in monitor.detail_log_view.toPlainText(), "失败作业详情显示错误文本")

    # ---- 4. 阶段条：run 卡片计数 ----
    summary = monitor.source._last_summary or {}
    run_stage = next((s for s in summary.get("stages", []) if s["key"] == "run"), None)
    check(run_stage is not None and run_stage["count_text"] == "56/60",
          "阶段 run 计数为 56/60（实际：%s）" % (run_stage["count_text"] if run_stage else None))

    # ---- 5. 主题切换不崩溃，viewport 刷新 ----
    for name in tm.theme_names():
        tm.apply(name)
        app.processEvents()
    check(True, "遍历全部主题切换无异常")

    # ---- 6. 假日志解析 ----
    monitor.watch_log("")  # 先清空
    with tempfile.TemporaryDirectory() as tmp:
        log_path = os.path.join(tmp, "runPex.log")
        _write_fake_pex_log(log_path)
        monitor.watch_log(log_path)  # watch 内部会 _poll 一次读完整个文件
        # source 的 250ms 定时器在离屏下不转，主动再 poll 一次确保收敛。
        monitor.source._poll()
        parsed = monitor.model.rowCount()
        check(parsed == 4, "假日志解析出 4 个作业（实际：%d）" % parsed)
        states = {j.state for j in monitor.model.all_jobs()}
        check(JwJobState.SUCCESS in states, "解析包含 SUCCESS")
        check(JwJobState.FAILED in states, "解析包含 FAILED")
        check(JwJobState.CANCELLED in states, "解析包含 CANCELLED（STOP→CANCELLED）")
        check(JwJobState.RUNNING in states, "解析包含 RUNNING（未 Done 的 job_003）")

    print()
    if failures:
        print("SELFTEST FAILED: %d 项" % len(failures))
        sys.exit(1)
    print("SELFTEST PASSED")
    sys.exit(0)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        run_selftest()
    else:
        run_visual()
