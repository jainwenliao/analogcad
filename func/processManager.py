# -*- coding: utf-8 -*-
"""应用退出时的后代进程与已注册 LSF 作业清理。"""

import os
import signal
import subprocess
import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class JwChildProcess:
    pid: int
    ppid: int
    name: str
    state: str


class JwProcessManager:
    """发现应用后代进程，并在界面关闭后异步终止它们。"""

    def __init__(self):
        self._bsub_job_ids = set()
        self._lock = threading.Lock()

    def running_children(self):
        """返回当前应用的非僵尸后代进程，按进程树深度由浅到深排列。"""
        return self._find_children(self._snapshot())

    def register_bsub_job(self, job_id):
        """登记本次应用提交且退出时需要 bkill 的 LSF job ID。"""
        job_id = str(job_id).strip()
        if job_id:
            with self._lock:
                self._bsub_job_ids.add(job_id)

    def unregister_bsub_job(self, job_id):
        with self._lock:
            self._bsub_job_ids.discard(str(job_id).strip())

    def registered_bsub_jobs(self):
        with self._lock:
            return sorted(self._bsub_job_ids)

    def terminate_async(self, processes=None):
        """启动后台清理；调用方应先隐藏并接受主窗口关闭事件。"""
        snapshot = list(processes) if processes is not None else self.running_children()
        thread = threading.Thread(
            target=self.terminate,
            args=(snapshot,),
            name="analog-cad-process-cleanup",
            daemon=False,
        )
        thread.start()
        return thread

    def terminate(self, processes=None):
        """先 SIGTERM，宽限后 SIGKILL；此方法会阻塞，请勿在 GUI 线程调用。"""
        processes = list(processes) if processes is not None else self.running_children()
        self._kill_registered_bsub_jobs()
        if not processes:
            return

        # 先处理叶子进程，避免父进程退出后丢失后代关系。
        for process in reversed(processes):
            self._send_signal(process.pid, signal.SIGTERM)

        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            if not self._alive_pids(processes):
                break
            time.sleep(0.1)

        remaining = self._alive_pids(processes)
        # 将等待期间新派生的后代也纳入强制清理。
        remaining.update(p.pid for p in self.running_children())
        for pid in sorted(remaining, reverse=True):
            self._send_signal(pid, signal.SIGKILL)

    @staticmethod
    def _snapshot():
        snapshot = {}
        proc_root = "/proc"
        try:
            entries = os.listdir(proc_root)
        except OSError:
            return snapshot

        for entry in entries:
            if not entry.isdigit():
                continue
            pid = int(entry)
            try:
                with open(os.path.join(proc_root, entry, "stat"), "r") as handle:
                    stat = handle.read()
                left = stat.index("(")
                right = stat.rindex(")")
                fields = stat[right + 2:].split()
                snapshot[pid] = JwChildProcess(
                    pid=pid,
                    ppid=int(fields[1]),
                    name=stat[left + 1:right],
                    state=fields[0],
                )
            except (OSError, ValueError, IndexError):
                continue
        return snapshot

    @staticmethod
    def _find_children(snapshot):
        root_pid = os.getpid()
        result = []
        visited = {root_pid}
        parents = {root_pid}
        while parents:
            level = [
                process for process in snapshot.values()
                if process.ppid in parents
                and process.pid not in visited
                and process.state != "Z"
            ]
            if not level:
                break
            level.sort(key=lambda process: process.pid)
            result.extend(level)
            visited.update(process.pid for process in level)
            parents = {process.pid for process in level}
        return result

    @staticmethod
    def _alive_pids(processes):
        alive = set()
        for process in processes:
            try:
                os.kill(process.pid, 0)
                alive.add(process.pid)
            except ProcessLookupError:
                pass
            except PermissionError:
                alive.add(process.pid)
        return alive

    @staticmethod
    def _send_signal(pid, sig):
        if pid <= 0 or pid == os.getpid():
            return
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass

    def _kill_registered_bsub_jobs(self):
        for job_id in self.registered_bsub_jobs():
            try:
                subprocess.run(
                    ["bkill", job_id],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        with self._lock:
            self._bsub_job_ids.clear()
