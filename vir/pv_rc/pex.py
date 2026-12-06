# -*- coding: utf-8 -*-
"""PEX 页面：布局参数提取的配置、运行与日志展示。

页面本身不设置任何本地样式，字体、配色与控件外观统一由
theme/styleSheet.py 中的应用级 QSS 控制，随主程序切换主题。
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from func.logManager import JwLogView
from func.readmeView import JwReadmeView
from widget.jobMonitor import JwJobMonitor

try:
    from func.pySkillApi import JwPySkillApi
except ImportError:  # 未安装 skillbridge / pyAether 时仍可离线使用页面
    JwPySkillApi = None


LVS_DEFINE_RE = re.compile(
    r"^\s*#DEFINE\s+(\w+)\s+(\S+)(?:\s*//\s*{([^}]*)})?"
)
LVS_OPTION_EXCLUDED = {"RC_RUN", "RC_FLOW"}

# Read Me 标签页内容直接在代码中维护，不再依赖外部文件。
# 支持 Markdown 语法，修改本常量后点击 Reload 即可刷新。
PEX_README_MARKDOWN = """# PEX 使用说明

布局参数提取（PEX）页面用于导出 CDL / GDS、运行 LVS 校验并提取寄生参数。
结果保存在 **Save Dir** 下自动生成的 `PEX_YYYYMMDD_HHMMSS` 目录中，
运行日志实时显示在 Log 标签页。

## Project Information
- **Project / Version / Platform**：项目名、版本与工艺平台。
- **Sch / Lay Lib · Cell · View**：原理图与版图的库、单元、视图；Sch View 默认 `schematic`，Lay View 默认 `layout`。
- **Cell List**：可选，批量 cell 列表文件。支持 2 列（`lib cell`）、3 列（`lib cell lay_view`）或 6 列（`sch_lib sch_cell sch_view lay_lib lay_cell lay_view`）；留空则使用上方 Sch / Lay 行信息。
- **CDL Path / GDS Path**：可选，填写后对应 Sch / Lay Cell 直接使用该文件，不再从 Virtuoso 导出。
- **Work Dir**：工作目录（需包含 `cds.lib`）。
- **Save Dir**：结果保存根目录。

## File Configuration
- **Include File**：CDL 导出时的 include 文件。
- **Layer Map**：GDS 导出层映射文件。

## LVS File
- **LVS Rule**：LVS 规则文件路径；填写后自动解析其中的 `#DEFINE` options，在下方 LVS Options 中生成可选项。
- **Virtual Connect**：YES / NO，开启虚拟连接；**Virtual Name** 为虚拟连接的 net 名称（默认 `VDD VSS`）。
- **Text Depth**：`None` / `PRIMARY` / `ALL`。识别不到 pin 或 short pin 时使用：PRIMARY 只识别顶层 pin，ALL 识别深层 pin。

## LVS Options
加载 LVS 规则文件后自动获取 options。常见问题：
- `DNW_pin` / `NW_pin` / `PW_pin` 丢失（不建议在 well 上打 pin），可设置 `#DEFINE ENABLE_WELL_TEXT TRUE`。
- 其它 option 需求可联系高岩。

## PEX / Extraction
- **PEX Tool**：`gxrc` / `rce`。
- **PEX Path**：PEX 工具路径。
- **Query / Cmd / Mapping / Pin / Hcell File**：提取相关配置文件。
- **Corner List**：工艺角列表，逗号或空格分隔。
- **Temperature**：仿真温度。
- **Extract Cmd / Power Extract / Power Nets**：提取命令、电源提取及电源 net。
- **Extract Mode / Couple Mode / Couple Abs Threshold / Couple Rel Threshold**：提取模式与耦合阈值。
- **Queue / Max Jobs / Calibre Tool / Extract Tool**：LSF 队列、最大并行作业数及工具选择。

## 运行
填写配置后点击 **Start Pex**；结果目录可通过 Log 页的 Open Result 按钮打开。
"""


def open_file(path):
    """用系统默认程序打开文件或目录。"""
    if sys.platform == "darwin":
        subprocess.Popen(["open", path])
    elif os.name == "nt":
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", path])


def append_log_record(log_file, action):
    """向 ALS_CAD.log 追加一条操作记录；失败不影响主流程。"""
    try:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(
                "%s %s %s\n"
                % (
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    os.environ.get("USER", ""),
                    action,
                )
            )
    except Exception:
        pass


class _Tee:
    """把 stdout 同时写到控制台与日志文件。"""

    def __init__(self, *streams):
        self._streams = streams

    def write(self, data):
        for stream in self._streams:
            try:
                stream.write(data)
            except Exception:
                pass

    def flush(self):
        for stream in self._streams:
            try:
                stream.flush()
            except Exception:
                pass

    def isatty(self):
        return False


class JwAlsRunPex:
    """PEX 批处理执行器：生成导出/LVS/PEX 脚本并调度 bsub 作业。"""

    def __init__(self, config_file):
        cfg = self.load_config_file(config_file)
        self.config_file = config_file

        self.project_name = cfg.get("Project", "")
        self.version = cfg.get("Version", "")
        self.platform = cfg.get("Platform", "")
        self.sch_view = (cfg.get("Sch View", "") or "").strip() or "schematic"
        self.lay_view = (cfg.get("Lay View", "") or "").strip() or "layout"
        self.sch_lib = (cfg.get("Sch Lib", "") or "").strip()
        self.sch_cell = (cfg.get("Sch Cell", "") or "").strip()
        self.lay_lib = (cfg.get("Lay Lib", "") or "").strip()
        self.lay_cell = (cfg.get("Lay Cell", "") or "").strip()
        self.cell_list = cfg.get("Cell List", "")
        self.cdl_path = cfg.get("CDL Path", "")
        self.gds_path = cfg.get("GDS Path", "")
        self.work_dir = cfg.get("Work Dir", "")
        self.save_dir = os.path.join(
            cfg.get("Save Dir", "") or ".",
            "PEX_%s" % datetime.now().strftime("%Y%m%d_%H%M%S"),
        )
        self.log_file = os.path.join(self.save_dir, "runPex.log")
        self.include_file = cfg.get("Include File", "")
        self.layer_map = cfg.get("Layer Map", "")
        self.lvs_rule_file = cfg.get("LVS Rule", "")
        self.virtual_connect = cfg.get("Virtual Connect", "YES")
        self.virtual_name = cfg.get("Virtual Name", "")
        self.text_depth = cfg.get("Text Depth", "None") or "None"
        self.lvs_options = cfg.get("LVS Options", {}) or {}
        self.pex_path = cfg.get("PEX Path", "")
        self.query_cmd = cfg.get("Query File", "")
        self.cmd_file = cfg.get("Cmd File", "")
        self.mapping_file = cfg.get("Mapping File", "")
        self.pin_file = cfg.get("Pin File", "")
        self.hcell_file = cfg.get("Hcell File", "")
        self.corner_list = cfg.get("Corner List", "").replace(",", " ")
        self.temperature = cfg.get("Temperature", "")
        self.extract_cmd = cfg.get("Extract Cmd", "")
        self.power_extract = cfg.get("Power Extract", "")
        self.power_nets = cfg.get("Power Nets", "")
        self.extract_mode = cfg.get("Extract Mode", "")
        self.couple_mode = cfg.get("Couple Mode", "")
        self.couple_abs_threshold = cfg.get("Couple Abs Threshold", "")
        self.couple_rel_threshold = cfg.get("Couple Rel Threshold", "")
        self.queue = cfg.get("Queue", "")
        try:
            self.max_jobs = max(1, int(cfg.get("Max Jobs", 60)))
        except (TypeError, ValueError):
            self.max_jobs = 60
        self.calibre_tool = cfg.get("Calibre Tool", "")
        self.extract_tool = cfg.get("Extract Tool", "")
        self.tool_list = [self.calibre_tool, self.extract_tool]

        self._stop_event = threading.Event()
        self._proc_lock = threading.Lock()
        self._active_procs = set()
        self._job_names_lock = threading.Lock()
        self._job_names = []
        self._job_ids_lock = threading.Lock()
        self._job_ids = set()
        self.result_dirs = []
        self.runscript = []

    @staticmethod
    def load_config_file(config_file):
        with open(config_file, "r", encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def _path_lib(sch_lib, lay_lib):
        return sch_lib or lay_lib

    @staticmethod
    def _ensure_dir(path):
        os.makedirs(path, exist_ok=True)
        return path

    def create_virtuoso_cdl_export_script(
        self, sch_lib, sch_cell, sch_view="schematic", export_dir=None
    ):
        save_path = export_dir or os.path.join(self.save_dir, sch_lib, sch_cell)
        self._ensure_dir(save_path)
        si_env = [
            'simStopList = ("auCdl")\n',
            'simViewList = ("auCdl" "%s")\n' % sch_view,
            'auCdlDefNetlistProc = "ansCdlSubcktCall"\n',
            'globalGndSig = ""\n',
            'globalPowerSig = ""\n',
            "shrinkFACTOR = 0\n",
            'checkScale = "meter"\n',
            "preserveDIO = 'nil\n",
            "checkDIOAREA = 'nil\n",
            "checkDIOPERI = 'nil\n",
            "preserveCAP = 'nil\n",
            "checkCAPVAL = 'nil\n",
            "checkCAPAREA = 'nil\n",
            "checkCAPPERI = 'nil\n",
            "preserveRES = 'nil\n",
            "checkRESVAL = 'nil\n",
            "checkRESSIZE = 'nil\n",
            'resistorModel = ""\n',
            "shortRES = 2000\n",
            "simNetlistHier = 't\n",
            "pinMAP = 'nil\n",
            "displayPININFO = 't\n",
            "checkLDD = 'nil\n",
            'incFILE = "%s"\n' % self.include_file,
            'connects = ""\n',
            'setEQUIV = ""\n',
            'simRunDir = "%s"\n' % save_path,
            'hnlNetlistFileName = "%s.cdl"\n' % sch_cell,
            'simSimulator = "auCdl"\n',
            'simViewName = "%s"\n' % sch_view,
            'simCellName = "%s"\n' % sch_cell,
            'simLibName = "%s"\n' % sch_lib,
            'cdlSimViewList = ("auCdl" "%s")\n' % sch_view,
            'cdlSimStopList = ("auCdl")\n',
        ]
        with open(os.path.join(save_path, "si.env"), "w", encoding="utf-8") as f:
            f.writelines(si_env)
        return "cd %s\nsi -batch -command netlist -cdslib %s/cds.lib" % (
            save_path,
            self.work_dir,
        )

    def create_virtuoso_gds_export_script(
        self, lay_lib, lay_cell, lay_view="layout", export_dir=None
    ):
        save_path = export_dir or os.path.join(self.save_dir, lay_lib, lay_cell)
        self._ensure_dir(save_path)
        cmd_parts = [
            "strmout",
            "-library '%s'" % lay_lib,
            "-strmFile '%s/%s.gds'" % (save_path, lay_cell),
            "-topCell '%s'" % lay_cell,
            "-view %s" % lay_view,
            "-summaryFile '%s/strmOut.sum'" % save_path,
            "-logFile '%s/strmOut.log'" % save_path,
        ]
        if self.layer_map and os.path.exists(self.layer_map):
            cmd_parts.append("-layerMap '%s'" % self.layer_map)
        cmd_parts.append(
            "-enableColoring -maxVertices '4000' -convertPin 'geometryAndText'"
        )
        return " ".join(cmd_parts)

    def create_aether_gds_export_script(
        self, lay_lib, lay_cell, lay_view="layout", export_dir=None
    ):
        save_path = export_dir or os.path.join(self.save_dir, lay_lib, lay_cell)
        self._ensure_dir(save_path)
        cmd_parts = [
            "asOut",
            "-gds %s/%s.gds" % (save_path, lay_cell),
            "-lib %s" % lay_lib,
            "-cell %s" % lay_cell,
            "-view %s" % lay_view,
        ]
        if self.layer_map:
            cmd_parts.append("-layerMap %s" % self.layer_map)
        cmd_parts.extend(
            [
                "-convertPinTo geometryAndText -hierDepth 50 -labelDepth 50 "
                "-donutNumSides 128 -ellipseNumSides 128 -text cdba",
                "-rectAsBoundary -maxVertex 2000",
                "-logFile %s/strmOut.log" % save_path,
            ]
        )
        return " ".join(cmd_parts)

    def create_aether_cdl_export_script(
        self, sch_lib, sch_cell, sch_view="schematic", export_dir=None
    ):
        save_path = export_dir or os.path.join(self.save_dir, sch_lib, sch_cell)
        self._ensure_dir(save_path)
        cdl_file = "%s/%s.cdl" % (save_path, sch_cell)
        log_file = "%s/cdlOut.log" % save_path
        cmd_parts = [
            "cd %s\n" % self.work_dir,
            "emy2netlist",
            sch_lib,
            sch_cell,
            sch_view,
            "-t cdl -ntlviewlist auCdl %s -ntlstoplist auCdl" % sch_view,
            "-libdef %s/lib.defs" % self.work_dir,
            "-o %s >& %s" % (cdl_file, log_file),
        ]
        return " ".join(cmd_parts)

    @staticmethod
    def _copy_file(src, dst):
        """复制文件；源文件不存在时返回 False，不中断流程。"""
        if not src or not os.path.isfile(src):
            return False
        shutil.copy2(src, dst)
        return True

    def _parse_orig_lvs_defines(self):
        orig_defines = {}
        if not self.lvs_rule_file or not os.path.isfile(self.lvs_rule_file):
            return orig_defines
        try:
            with open(
                self.lvs_rule_file, "r", encoding="latin-1", errors="replace"
            ) as f:
                for line in f:
                    m = re.match(r"^\s*#DEFINE\s+(\w+)\s+(\S+)", line)
                    if m:
                        orig_defines[m.group(1)] = m.group(2)
        except Exception as e:
            print("[WARN] Failed to read original LVS defines: %s" % e, flush=True)
        return orig_defines

    def create_calibre_lvs_script(self, lay_lib, lay_cell, sch_lib, sch_cell):
        path_lib = self._path_lib(sch_lib, lay_lib)
        save_path = os.path.join(self.save_dir, path_lib, lay_cell)
        self._ensure_dir(save_path)
        local_lvs_rule = ""

        if not (self.lvs_rule_file and os.path.isfile(self.lvs_rule_file)):
            print(
                "[ERROR] LVS rule file is empty or not found: %s"
                % self.lvs_rule_file,
                flush=True,
            )
            return ""

        if self.lvs_rule_file and os.path.isfile(self.lvs_rule_file):
            orig_defines = self._parse_orig_lvs_defines()
            lvs_rule_name = os.path.basename(self.lvs_rule_file)
            local_lvs_rule = os.path.join(save_path, lvs_rule_name)
            shutil.copy2(self.lvs_rule_file, local_lvs_rule)
            os.chmod(local_lvs_rule, 0o755)
            with open(
                local_lvs_rule, "r", encoding="utf-8", errors="replace"
            ) as f:
                content = f.read()

            subs = [
                (r"(#DEFINE\s+RC_RUN\b\s+)\w+", r"\g<1>TRUE"),
                (r"(#DEFINE\s+CCI\b\s+)(?:CCI|XRC)", r"\g<1>CCI"),
                (r'(LAYOUT\s+PRIMARY\s+)".*?"', r'\1"%s"' % lay_cell),
                (
                    r'(LAYOUT\s+PATH\s+)".*?"',
                    r'\1"%s/%s.gds"' % (save_path, lay_cell),
                ),
                (r'(SOURCE\s+PRIMARY\s+)".*?"', r'\1"%s"' % sch_cell),
                (
                    r'(SOURCE\s+PATH\s+)".*?"',
                    r'\1"%s/%s.cdl"' % (save_path, sch_cell),
                ),
                (
                    r"(VIRTUAL\s+CONNECT\s+COLON\s+)(?:YES|NO)",
                    r"\g<1>%s" % self.virtual_connect,
                ),
            ]
            for pattern, repl in subs:
                content = re.sub(pattern, repl, content)

            for opt_name, opt_val in self.lvs_options.items():
                if not opt_name or opt_val is None:
                    continue
                if str(opt_name).upper() in LVS_OPTION_EXCLUDED:
                    continue
                orig_val = orig_defines.get(opt_name)
                if orig_val is not None and str(orig_val) == str(opt_val):
                    print(
                        "[INFO] LVS Option '%s' unchanged (=%s), keep original."
                        % (opt_name, orig_val),
                        flush=True,
                    )
                    continue
                content = re.sub(
                    r"^(\s*#DEFINE\s+%s\s+)\S+" % re.escape(str(opt_name)),
                    lambda m, v=str(opt_val): m.group(1) + v,
                    content,
                    flags=re.MULTILINE,
                )
                print(
                    "[INFO] LVS Option '%s': %s -> %s"
                    % (opt_name, orig_val, opt_val),
                    flush=True,
                )

            content = re.sub(
                r"^[ \t]*TEXT[ \t]+DEPTH[ \t]+\S+[ \t]*\r?\n",
                "",
                content,
                flags=re.MULTILINE,
            )
            content = re.sub(
                r"^[ \t]*PORT[ \t]+DEPTH[ \t]+\S+[ \t]*\r?\n",
                "",
                content,
                flags=re.MULTILINE,
            )

            text_depth = (self.text_depth or "None").strip().upper()
            depth_lines = []
            if text_depth == "PRIMARY":
                depth_lines = ["TEXT DEPTH PRIMARY"]
            elif text_depth == "ALL":
                depth_lines = ["TEXT DEPTH ALL", "PORT DEPTH ALL"]
            if depth_lines:
                new_lines = []
                inserted = False
                for line in content.split("\n"):
                    if not inserted and re.match(
                        r"^[ \t]*LVS[ \t]+GROU?ND[ \t]+NAME\b",
                        line,
                        re.IGNORECASE,
                    ):
                        new_lines.extend(depth_lines)
                        inserted = True
                    new_lines.append(line)
                if not inserted:
                    if new_lines and new_lines[-1] != "":
                        new_lines.append("")
                    new_lines.extend(depth_lines)
                content = "\n".join(new_lines)
                print(
                    "[INFO] TEXT DEPTH mode=%s, inserted: %s"
                    % (text_depth, depth_lines),
                    flush=True,
                )
            else:
                print(
                    "[INFO] TEXT DEPTH mode=None, no TEXT/PORT DEPTH inserted.",
                    flush=True,
                )

            if self.virtual_name.strip():
                content = re.sub(
                    r"^(\s*)(VIRTUAL\s+CONNECT\s+NAME\s+.*)$",
                    r"\1//\2",
                    content,
                    flags=re.MULTILINE,
                )
                quoted_names = " ".join(
                    '"%s"' % name for name in self.virtual_name.split()
                )
                content = re.sub(
                    r"^(.*VIRTUAL\s+CONNECT\s+COLON\s+.*)$",
                    r"\1\nVIRTUAL CONNECT NAME %s" % quoted_names,
                    content,
                    flags=re.MULTILINE,
                )
            with open(local_lvs_rule, "w", encoding="utf-8") as f:
                f.write(content)

        if self.hcell_file and os.path.isfile(self.hcell_file):
            local_hcell_name = os.path.basename(self.hcell_file)
            self._copy_file(self.hcell_file, save_path)
        else:
            open(os.path.join(save_path, "hcell"), "a").close()
            local_hcell_name = "hcell"

        query_cmd_name = ""
        if self.query_cmd and os.path.isfile(self.query_cmd):
            query_cmd_name = os.path.basename(self.query_cmd)
            self._copy_file(self.query_cmd, save_path)

        script_list = ["cd %s" % save_path]
        if local_lvs_rule:
            script_list.extend(
                [
                    'if [ ! -f "%s" ]; then' % local_lvs_rule,
                    '    echo "ERROR: local lvs rule file not found"',
                    "    exit 1",
                    "fi",
                ]
            )
        script_list.extend(
            [
                "",
                "set -o pipefail",
                "calibre -lvs -spice layout.spi -hier -turbo 1 "
                "-hcell %s/%s %s 2>&1 | tee ./lvs.log"
                % (save_path, local_hcell_name, local_lvs_rule),
                "LVS_RC=$?",
                "set +o pipefail",
                "",
                "if [ $LVS_RC -ne 0 ]; then",
                '    echo "ERROR: calibre lvs command failed"',
                "    exit 1",
                "fi",
                "",
                'if [ ! -f "lvs.rep" ]; then',
                '    echo "ERROR: lvs.rep not found, LVS may not have produced '
                'a report"',
                "    exit 1",
                "fi",
                "",
                'if grep -qw "CORRECT" lvs.rep && '
                '! grep -q "INCORRECT" lvs.rep; then',
                '    echo "LVS PASSED: CORRECT found in lvs.rep"',
                "else",
                '    echo "ERROR: LVS FAILED: CORRECT not found or INCORRECT '
                'present in lvs.rep"',
                "    exit 1",
                "fi",
                "",
            ]
        )
        if query_cmd_name:
            script_list.append(
                "calibre -query_input %s -query svdb %s 2>&1 | tee "
                "./lvs_query.log" % (query_cmd_name, lay_cell)
            )
        return "\n".join(script_list)

    def _create_corner_file(self, save_path, table_subdir, extension, style):
        """按 corner × temperature 生成 corner_file，返回路径与 corner 名称。"""
        captab_path = os.path.join(self.pex_path, table_subdir)
        corner_list = self.corner_list.split()
        temperature_list = self.temperature.split()
        if not os.path.isdir(captab_path):
            print("[ERROR] CAPTAB path not found: %s" % captab_path)
            return None, []
        if not corner_list:
            print("[ERROR] Corner List is empty!")
            return None, []
        if not temperature_list:
            print("[ERROR] Temperature List is empty!")
            return None, []

        table_files = [
            os.path.join(captab_path, name)
            for name in os.listdir(captab_path)
            if name.lower().endswith(extension) and not name.startswith(".")
        ]
        lines = []
        corner_names = []
        for corner in corner_list:
            corner_upper = corner.upper()
            matched = next(
                (
                    table_file
                    for table_file in table_files
                    if corner_upper in os.path.basename(table_file).upper()
                ),
                None,
            )
            if not matched:
                print(
                    "[WARN] No %s file matched corner '%s', skipped."
                    % (extension, corner)
                )
                continue
            for temp in temperature_list:
                corner_name = "%s_%s" % (corner, temp)
                corner_names.append(corner_name)
                if style == "rce":
                    lines.append("CORNER_NAME: %s" % corner_name)
                    lines.append("TABLE: %s" % matched)
                    lines.append("USE_TEMPERATURE: %s" % temp)
                else:
                    lines.append("CORNER_NAME %s" % corner_name)
                    lines.append("CAPTAB %s" % matched)
                    lines.append("TEMPERATURE %s" % temp)
                lines.append("")
        if not lines:
            print("[ERROR] No valid corner entry generated!")
            return None, []

        self._ensure_dir(save_path)
        corner_file = os.path.join(save_path, "corner_file")
        with open(corner_file, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        print("[INFO] Corner Section generated: %s" % corner_file)
        return corner_file, corner_names

    def create_glory_corner_file(self, save_path):
        return self._create_corner_file(save_path, "CAPTAB", ".captab", "glory")

    def create_rce_corner_file(self, save_path):
        return self._create_corner_file(save_path, "TABLE", ".table", "rce")

    def create_glory_pex_script(self, lay_lib, lay_cell, sch_lib, sch_cell):
        path_lib = self._path_lib(sch_lib, lay_lib)
        save_path = os.path.join(self.save_dir, path_lib, lay_cell)
        self._ensure_dir(save_path)
        corner_file, corner_names = self.create_glory_corner_file(save_path)
        corner_name_string = " ".join(corner_names)
        if not os.path.isfile(self.cmd_file):
            print("[ERROR] Glory cmd file not found: %s" % self.cmd_file)
            return ""

        local_cmd_file = os.path.join(save_path, os.path.basename(self.cmd_file))
        self._copy_file(self.cmd_file, local_cmd_file)
        os.chmod(local_cmd_file, 0o755)
        local_pin_file = (
            os.path.join(save_path, os.path.basename(self.pin_file))
            if self.pin_file
            else ""
        )
        local_map_file = (
            os.path.join(save_path, os.path.basename(self.mapping_file))
            if self.mapping_file
            else ""
        )
        self._copy_file(self.pin_file, local_pin_file)
        self._copy_file(self.mapping_file, local_map_file)

        with open(
            local_cmd_file, "r", encoding="utf-8", errors="replace"
        ) as f:
            content = f.read()

        new_lines = []
        for line in content.split("\n"):
            stripped = line.lstrip()
            if stripped.startswith("EXT_CELL"):
                line = "EXT_CELL %s" % lay_cell
            elif stripped.startswith("CAPTAB"):
                line = "*" + line
            elif stripped.startswith("LAYER_MAPPING_FILE"):
                if local_map_file:
                    line = "LAYER_MAPPING_FILE %s" % local_map_file
            elif stripped.startswith("CALIBRE_INPUT") and "QUERY_CMD" in line:
                if self.query_cmd:
                    line = "CALIBRE_INPUT{ QUERY_CMD %s/%s }" % (
                        save_path,
                        os.path.basename(self.query_cmd),
                    )
            elif (
                stripped.startswith("CALIBRE_INPUT")
                and "OPTIONAL_DEVICE_PIN_FILE" in line
            ):
                if local_pin_file:
                    line = (
                        "CALIBRE_INPUT{ OPTIONAL_DEVICE_PIN_FILE %s }"
                        % local_pin_file
                    )
            elif stripped.startswith("NETLIST_FILE") and "FILE_NAME" in line:
                line = "NETLIST_FILE{ FILE_NAME %s.dspf }" % lay_cell
            elif stripped.startswith("NETLIST_FILE") and "SUBCKT_FILE" in line:
                line = "NETLIST_FILE{ SUBCKT_FILE %s/%s.cdl }" % (
                    save_path,
                    sch_cell,
                )
            elif stripped.startswith("COUPLING_CAP_REPORT"):
                line = "COUPLING_CAP_REPORT %s.cc_rep" % lay_cell
            elif stripped.startswith("EXT_POWER"):
                line = "EXT_POWER %s" % self.power_extract
            elif stripped.startswith("PG_NETS"):
                line = "PG_NETS\t%s" % self.power_nets
            elif stripped.startswith("EXT_MODE"):
                if self.extract_mode == "RC":
                    line = "EXT_MODE\t%s" % self.extract_mode
            elif stripped.startswith("*") and "MULTI_CORNER" in line:
                if corner_file and corner_name_string:
                    new_lines.extend(
                        [
                            "MULTI_CORNER {",
                            "    CORNER_FILE %s" % corner_file,
                            "    SELECTED_CORNER %s" % corner_name_string,
                            "}",
                            line,
                        ]
                    )
                    continue
                print("[ERROR] MULTI_CORNER is not be activated.")
            elif stripped.startswith("COUPLE_TO_GROUND") and "MODE" in line:
                line = "COUPLE_TO_GROUND { MODE %s }" % self.couple_mode
            elif (
                stripped.startswith("COUPLE_TO_GROUND")
                and "ABS_THRESHOLD" in line
            ):
                line = (
                    "COUPLE_TO_GROUND { ABS_THRESHOLD %s }"
                    % self.couple_abs_threshold
                )
            elif (
                stripped.startswith("COUPLE_TO_GROUND")
                and "REL_THRESHOLD" in line
            ):
                line = (
                    "COUPLE_TO_GROUND { REL_THRESHOLD %s }"
                    % self.couple_rel_threshold
                )
            elif stripped.startswith("TEMPERATURE"):
                line = "*" + line
            new_lines.append(line)

        with open(local_cmd_file, "w", encoding="utf-8") as f:
            f.write("\n".join(new_lines))
        return "%s -c %s" % (self.extract_cmd, local_cmd_file)

    def create_rce_pex_script(self, lay_lib, lay_cell, sch_lib, sch_cell):
        path_lib = self._path_lib(sch_lib, lay_lib)
        save_path = os.path.join(self.save_dir, path_lib, lay_cell)
        self._ensure_dir(save_path)
        corner_file, corner_names = self.create_rce_corner_file(save_path)
        corner_name_string = " ".join(corner_names)
        if not os.path.isfile(self.cmd_file):
            print("[ERROR] rce cmd file not found: %s" % self.cmd_file)
            return ""

        local_cmd_file = os.path.join(save_path, os.path.basename(self.cmd_file))
        self._copy_file(self.cmd_file, local_cmd_file)
        os.chmod(local_cmd_file, 0o755)
        local_pin_file = (
            os.path.join(save_path, os.path.basename(self.pin_file))
            if self.pin_file
            else ""
        )
        local_map_file = (
            os.path.join(save_path, os.path.basename(self.mapping_file))
            if self.mapping_file
            else ""
        )
        self._copy_file(self.pin_file, local_pin_file)
        self._copy_file(self.mapping_file, local_map_file)

        with open(
            local_cmd_file, "r", encoding="utf-8", errors="replace"
        ) as f:
            content = f.read()

        new_lines = []
        for line in content.split("\n"):
            stripped = line.lstrip()
            if stripped.startswith("TOP_CELL"):
                line = "TOP_CELL %s" % lay_cell
            elif stripped.startswith("TABLE"):
                line = "#" + line
            elif stripped.startswith("LAYER_MAP"):
                if local_map_file:
                    line = "LAYER_MAP %s" % local_map_file
            elif stripped.startswith("QUERY_FILE"):
                if self.query_cmd:
                    line = "QUERY_FILE : %s/%s" % (
                        save_path,
                        os.path.basename(self.query_cmd),
                    )
            elif stripped.startswith("OPTIONAL_DEVICE_PIN_FILE"):
                if local_pin_file:
                    line = "OPTIONAL_DEVICE_PIN_FILE : %s" % local_pin_file
            elif stripped.startswith("NETLIST_FILE"):
                line = "NETLIST_FILE : %s.dspf" % lay_cell
            elif stripped.startswith("SPICE_SUBCKT_FILE"):
                line = "SPICE_SUBCKT_FILE : %s/%s.cdl" % (save_path, sch_cell)
            elif stripped.startswith("OUTPUT_CC_REPORT"):
                line = "OUTPUT_CC_REPORT : %s.cc_rep" % lay_cell
            elif stripped.startswith("RCMODE"):
                if self.extract_mode == "RC":
                    line = "RCMODE : %s" % self.extract_mode
            elif stripped.startswith("SKIP_POWER_NETS"):
                line = "SKIP_POWER_NETS : %s" % (
                    "false" if self.power_extract == "YES" else "true"
                )
            elif stripped.startswith("POWER_NETS"):
                line = "POWER_NETS : %s" % self.power_nets
            elif stripped.startswith("COUPLING_TO_GROUND"):
                line = "COUPLING_TO_GROUND : %s" % (
                    "true" if self.couple_mode == "YES" else "false"
                )
            elif stripped.startswith("CC_VALUE_THRESH"):
                line = "CC_VALUE_THRESH : %s" % self.couple_abs_threshold
            elif stripped.startswith("CC_RATIO_THRESH"):
                line = "CC_RATIO_THRESH : %s" % self.couple_rel_threshold
            elif "SMC_FILE" in stripped:
                line = "SMC_FILE : %s" % corner_file
            elif "SMC_CORNERS" in stripped:
                line = "SMC_CORNERS : %s" % corner_name_string
            new_lines.append(line)

        with open(local_cmd_file, "w", encoding="utf-8") as f:
            f.write("\n".join(new_lines))
        return "%s %s" % (self.extract_cmd, local_cmd_file)

    def create_run_pex_script(
        self,
        lay_lib,
        lay_cell,
        lay_view=None,
        sch_lib=None,
        sch_cell=None,
        sch_view=None,
    ):
        lay_view = lay_view or self.lay_view or "layout"
        sch_view = sch_view or self.sch_view or "schematic"
        sch_lib = sch_lib or lay_lib
        sch_cell = sch_cell or lay_cell
        path_lib = self._path_lib(sch_lib, lay_lib)
        time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_path = os.path.join(self.save_dir, path_lib, lay_cell)
        result_dir = os.path.join(self.save_dir, path_lib, "result")
        if os.path.exists(save_path):
            shutil.rmtree(save_path, ignore_errors=True)
        self._ensure_dir(save_path)

        if self.config_file and os.path.isfile(self.config_file):
            try:
                local_config_path = os.path.join(
                    save_path, os.path.basename(self.config_file)
                )
                shutil.copy2(self.config_file, local_config_path)
                print(
                    "[INFO] Config file copied to: %s" % local_config_path,
                    flush=True,
                )
            except Exception as e:
                print(
                    "[WARN] Failed to copy config file to %s: %s"
                    % (save_path, e),
                    flush=True,
                )

        use_gds_path = bool(self.gds_path) and os.path.isfile(self.gds_path)
        use_cdl_path = bool(self.cdl_path) and os.path.isfile(self.cdl_path)
        if use_gds_path or use_cdl_path:
            print(
                "[INFO] Using provided CDL/GDS path: GDS=%s, CDL=%s"
                % ("YES" if use_gds_path else "NO",
                   "YES" if use_cdl_path else "NO"),
                flush=True,
            )
            if (not use_gds_path or not use_cdl_path) and self.platform not in (
                "virtuoso",
                "aether",
            ):
                print("Only virtuoso/aether supported now!")
                return None

        if use_gds_path:
            gds_script = 'cp -f "%s" "%s/%s.gds"' % (
                self.gds_path,
                save_path,
                lay_cell,
            )
            print(
                "[INFO] GDS Path provided, will copy instead of export: "
                "%s -> %s/%s.gds" % (self.gds_path, save_path, lay_cell),
                flush=True,
            )
        elif self.platform == "virtuoso":
            gds_script = self.create_virtuoso_gds_export_script(
                lay_lib, lay_cell, lay_view, export_dir=save_path
            )
        else:
            gds_script = self.create_aether_gds_export_script(
                lay_lib, lay_cell, lay_view, export_dir=save_path
            )

        if use_cdl_path:
            cdl_script = 'cp -f "%s" "%s/%s.cdl"' % (
                self.cdl_path,
                save_path,
                sch_cell,
            )
            print(
                "[INFO] CDL Path provided, will copy instead of export: "
                "%s -> %s/%s.cdl" % (self.cdl_path, save_path, sch_cell),
                flush=True,
            )
        elif self.platform == "virtuoso":
            cdl_script = self.create_virtuoso_cdl_export_script(
                sch_lib, sch_cell, sch_view, export_dir=save_path
            )
        else:
            cdl_script = self.create_aether_cdl_export_script(
                sch_lib, sch_cell, sch_view, export_dir=save_path
            )

        lvs_script = self.create_calibre_lvs_script(
            lay_lib, lay_cell, sch_lib, sch_cell
        )
        if not lvs_script:
            print("[ERROR] Failed to create LVS script, aborting.")
            return None
        if self.extract_cmd == "gxrc":
            pex_script = self.create_glory_pex_script(
                lay_lib, lay_cell, sch_lib, sch_cell
            )
        elif self.extract_cmd == "empExtract":
            pex_script = self.create_rce_pex_script(
                lay_lib, lay_cell, sch_lib, sch_cell
            )
        else:
            print("Only glory/rce supported now!")
            return None
        if not pex_script:
            print("[ERROR] Failed to create pex script, aborting.")
            return None

        pex_script_file = os.path.join(save_path, "pex.sh")
        run_script_file = os.path.join(save_path, "runPex.sh")
        script_list = [
            "#!/bin/bash",
            "# ============================================================",
            "# Generated: %s" % time_str,
            "# Design Sch library: %s" % sch_lib,
            "# Design Sch cell: %s" % sch_cell,
            "# Design Sch view: %s" % sch_view,
            "# Design Lay library: %s" % lay_lib,
            "# Design Lay cell: %s" % lay_cell,
            "# Design Lay view: %s" % lay_view,
            "# Project Path: %s" % self.work_dir,
            "# Run Path: %s" % save_path,
            "# LVS File: %s" % self.lvs_rule_file,
            "# Pex File: %s" % self.cmd_file,
            "# ============================================================",
            "",
            'RESULT_DIR="%s"' % result_dir,
            'if [ ! -d "$RESULT_DIR" ]; then',
            '    echo "Result dir not found, creating: $RESULT_DIR"',
            '    mkdir -p "$RESULT_DIR"',
            "fi",
            "",
            "# --- Step 1: Prepare GDS file ---",
            'echo ""',
            'echo "[1] Preparing GDS file ..."',
            "cd %s" % self.work_dir,
            "",
            gds_script,
            "",
            "if [ $? -ne 0 ]; then",
            '    echo "GDS file export failed!"',
            "    exit 1",
            "fi",
            'echo "GDS file ready"',
            "",
            "# --- Step 2: Prepare CDL netlist ---",
            'echo ""',
            'echo "[2] Preparing CDL netlist ..."',
            cdl_script,
            "if [ $? -ne 0 ]; then",
            '    echo "CDL netlist export failed!"',
            "    exit 1",
            "fi",
            'echo "CDL netlist ready"',
            "",
            "# --- Step 3: Run LVS ---",
            'echo ""',
            'echo "[3] Begin running LVS ..."',
            "",
            'if [ ! -f "%s/%s.gds" ]; then' % (save_path, lay_cell),
            '    echo "ERROR: GDS file not found: %s/%s.gds"'
            % (save_path, lay_cell),
            "    exit 1",
            "fi",
            "",
            'if [ ! -f "%s/%s.cdl" ]; then' % (save_path, sch_cell),
            '    echo "ERROR: CDL file not found: %s/%s.cdl"'
            % (save_path, sch_cell),
            "    exit 1",
            "fi",
            "",
            'echo "GDS and CDL files found, starting LVS ..."',
            lvs_script,
            "if [ $? -ne 0 ]; then",
            '    echo "LVS failed!"',
            "    exit 1",
            "fi",
            'echo "LVS completed successfully"',
            "",
            pex_script,
            "if [ $? -ne 0 ]; then",
            '    echo "PEX failed!"',
            "    exit 1",
            "fi",
            'echo "PEX completed successfully"',
            "",
            "# --- Step 4: Archive PEX result (*.dspf*) ---",
            'echo ""',
            'echo "[4] Archiving PEX result files ..."',
            "",
            "MAX_WAIT=60",
            "WAIT_INTERVAL=2",
            "ELAPSED=0",
            'SPF_FILES=$(find "%s" -maxdepth 1 -type f -name "*.dspf*")'
            % save_path,
            'while [ -z "$SPF_FILES" ] && [ $ELAPSED -lt $MAX_WAIT ]; do',
            '    echo "No *.dspf* file yet, waiting ${WAIT_INTERVAL}s ... '
            '(${ELAPSED}/${MAX_WAIT}s)"',
            "    sleep $WAIT_INTERVAL",
            "    ELAPSED=$((ELAPSED + WAIT_INTERVAL))",
            '    SPF_FILES=$(find "%s" -maxdepth 1 -type f -name "*.dspf*")'
            % save_path,
            "done",
            "",
            'if [ -z "$SPF_FILES" ]; then',
            '    echo "WARNING: No *.dspf* file generated after ${MAX_WAIT}s, '
            'nothing to archive."',
            '    echo "PEX FAILED: no spf file generated"',
            "else",
            "    for f in $SPF_FILES; do",
            '        filename=$(basename "$f")',
            '        echo "Moving $f -> $RESULT_DIR/$filename"',
            '        mv -f "$f" "$RESULT_DIR/"',
            '        ln -sf "$RESULT_DIR/$filename" "$f"',
            '        echo "Created symlink: $f -> $RESULT_DIR/$filename"',
            "    done",
            '    echo "PEX result archived to: $RESULT_DIR"',
            '    echo "PEX PASSED: spf files archived"',
            "fi",
            'echo "All steps completed successfully!"',
            "",
            "CHILDREN=$(pgrep -P $$ 2>/dev/null)",
            'if [ -n "$CHILDREN" ]; then',
            "    kill -TERM $CHILDREN 2>/dev/null || true",
            "    sleep 1",
            "    for pid in $CHILDREN; do",
            '        if kill -0 "$pid" 2>/dev/null; then',
            '            kill -KILL "$pid" 2>/dev/null || true',
            "        fi",
            "    done",
            "fi",
            "pkill -TERM -P $$ 2>/dev/null || true",
            "sleep 1",
            "pkill -KILL -P $$ 2>/dev/null || true",
            "exec 1>&- 2>&-",
            "exit 0",
        ]
        with open(pex_script_file, "w", encoding="utf-8") as f:
            f.write("\n".join(script_list))
        os.chmod(pex_script_file, 0o755)

        run_script_list = [
            "#!/bin/bash",
            "source /apps/imctf/cad/init/initProj/df2/proj_bash/%s.sh"
            % self.project_name,
            "module unload glory",
            "module unload calibre",
            "module unload rcexplore",
        ]
        run_script_list.extend(tool for tool in self.tool_list if tool)
        job_name = "JW_PEX*%s*%s*%s" % (path_lib, lay_cell, os.getpid())
        with self._job_names_lock:
            self._job_names.append(job_name)
        run_script_list.append(
            '( bsub -Is -q %s -n 1 -J "%s" %s ) 2>&1 | tee %s/run.log'
            % (self.queue, job_name, pex_script_file, save_path)
        )
        run_script_list.extend(
            [
                'echo ""',
                'echo "Checking run.log for errors ..."',
                'if [ -f "%s/run.log" ]; then' % save_path,
                '    if grep -qE "GDS file export failed!|CDL netlist export '
                'failed!|ERROR:|LVS failed!|PEX failed!" '
                '"%s/run.log" 2>&1; then' % save_path,
                '        echo "ERROR: Found error keywords in run.log, '
                'exiting with failure."',
                '        grep -E "GDS file export failed!|CDL netlist export '
                'failed!|ERROR:|LVS failed!|PEX failed!" "%s/run.log"'
                % save_path,
                "        exit 1",
                "    else",
                '        echo "No error keywords found in run.log."',
                "    fi",
                "else",
                '    echo "WARNING: run.log not found, skipping error check."',
                "fi",
            ]
        )
        with open(run_script_file, "w", encoding="utf-8") as f:
            f.write("\n".join(run_script_list))
        os.chmod(run_script_file, 0o755)
        return run_script_file

    def parse_cell_list(self):
        if not self.cell_list or not os.path.exists(self.cell_list):
            return []
        cell_list = []
        with open(self.cell_list, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split()
                if len(parts) == 2:
                    lib, cell = parts
                    cell_list.append(
                        [lib, cell, self.sch_view, lib, cell, self.lay_view]
                    )
                elif len(parts) == 3:
                    lib, cell, lay_view = parts
                    cell_list.append(
                        [lib, cell, self.sch_view, lib, cell, lay_view]
                    )
                elif len(parts) == 6:
                    cell_list.append(parts)
        return cell_list

    def batch_run(self):
        log_dir = os.path.dirname(self.log_file)
        try:
            os.makedirs(log_dir, exist_ok=True)
        except Exception as e:
            print("[WARN] Cannot create log dir %s: %s" % (log_dir, e))

        log_fp = None
        try:
            log_fp = open(
                self.log_file,
                "w",
                buffering=1,
                encoding="utf-8",
                errors="replace",
            )
        except Exception as e:
            print("[WARN] Cannot create log file %s: %s" % (self.log_file, e))

        original_stdout = sys.stdout
        if log_fp is not None:
            sys.stdout = _Tee(original_stdout, log_fp)
        try:
            print("[INFO] Log file: %s" % self.log_file, flush=True)
            print(
                "[INFO] Batch started at %s"
                % datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                flush=True,
            )
            self._do_batch_run()
        finally:
            if log_fp is not None:
                try:
                    print(
                        "[INFO] Batch finished at %s"
                        % datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        flush=True,
                    )
                finally:
                    sys.stdout = original_stdout
                try:
                    log_fp.flush()
                    log_fp.close()
                except Exception:
                    pass

    def stop(self):
        print("\n[INFO] Stop requested: terminating all PEX jobs ...", flush=True)
        self._stop_event.set()
        with self._proc_lock:
            procs = list(self._active_procs)
        for proc in procs:
            if proc.poll() is not None:
                continue
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass

        with self._job_names_lock:
            names = list(self._job_names)
        for name in names:
            try:
                subprocess.run(
                    'bkill -J "%s"' % name,
                    shell=True,
                    capture_output=True,
                    timeout=10,
                )
                print("[INFO] bkill -J %s" % name, flush=True)
            except Exception:
                pass

        with self._job_ids_lock:
            job_ids = list(self._job_ids)
        for job_id in job_ids:
            try:
                subprocess.run(
                    "bkill %s" % job_id,
                    shell=True,
                    capture_output=True,
                    timeout=10,
                )
                print("[INFO] bkill %s" % job_id, flush=True)
            except Exception:
                pass

        time.sleep(1.0)
        for proc in procs:
            if proc.poll() is not None:
                continue
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _finalize_results(self, design_list):
        expected = {}
        for sch_lib, sch_cell, _sv, lay_lib, lay_cell, _lv in design_list:
            path_lib = self._path_lib(sch_lib, lay_lib)
            expected.setdefault(path_lib, set()).add((lay_lib, lay_cell))
        spf_pattern = re.compile(r"^(.+?)\.dspf(?:\..*)?$")

        for result_dir in self.result_dirs:
            path_lib = os.path.basename(os.path.dirname(result_dir))
            expected_cells = expected.get(path_lib, set())
            actual_cells = set()
            if os.path.isdir(result_dir):
                for fname in os.listdir(result_dir):
                    if fname.startswith("."):
                        continue
                    match = spf_pattern.match(fname)
                    if match:
                        actual_cells.add(match.group(1))

            os.makedirs(result_dir, exist_ok=True)
            correct_list = []
            incorrect_list = []
            for lay_lib, lay_cell in sorted(expected_cells):
                if lay_cell in actual_cells:
                    correct_list.append("%s %s" % (lay_lib, lay_cell))
                else:
                    incorrect_list.append("%s %s" % (lay_lib, lay_cell))

            expected_cell_names = {cell for _, cell in expected_cells}
            unexpected = actual_cells - expected_cell_names
            if unexpected:
                print(
                    "[WARN] Unexpected dspf cells in %s (not in cell list): %s"
                    % (result_dir, sorted(unexpected)),
                    flush=True,
                )

            with open(
                os.path.join(result_dir, "correct.txt"), "w", encoding="utf-8"
            ) as f:
                if correct_list:
                    f.write("\n".join(correct_list) + "\n")
            with open(
                os.path.join(result_dir, "incorrect.txt"), "w", encoding="utf-8"
            ) as f:
                if incorrect_list:
                    f.write("\n".join(incorrect_list) + "\n")

            print(
                "[INFO] Finalized %s: correct=%d, incorrect=%d"
                % (result_dir, len(correct_list), len(incorrect_list)),
                flush=True,
            )

    def _build_design_list(self):
        design_list = self.parse_cell_list()
        if design_list:
            return [
                [
                    sch_lib,
                    sch_cell,
                    sch_view or self.sch_view or "schematic",
                    lay_lib,
                    lay_cell,
                    lay_view or self.lay_view or "layout",
                ]
                for sch_lib, sch_cell, sch_view, lay_lib, lay_cell, lay_view
                in design_list
            ]
        if not (
            self.sch_lib and self.sch_cell and self.lay_lib and self.lay_cell
        ):
            print(
                "[ERROR] No cell list, and Sch/Lay Lib/Cell incomplete.",
                flush=True,
            )
            return []
        return [
            [
                self.sch_lib,
                self.sch_cell,
                self.sch_view,
                self.lay_lib,
                self.lay_cell,
                self.lay_view,
            ]
        ]

    def _clean_result_dirs(self):
        for result_dir in self.result_dirs:
            os.makedirs(result_dir, exist_ok=True)
            for fname in os.listdir(result_dir):
                if not (
                    fname in ("correct.txt", "incorrect.txt")
                    or ".dspf" in fname
                ):
                    continue
                fpath = os.path.join(result_dir, fname)
                try:
                    if os.path.islink(fpath) or os.path.isfile(fpath):
                        os.remove(fpath)
                except Exception as e:
                    print(
                        "[WARN] Failed to clean %s: %s" % (fpath, e),
                        flush=True,
                    )

    @staticmethod
    def _count_entries(path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return len(
                    [line for line in f.read().splitlines() if line.strip()]
                )
        except Exception:
            return None

    def _collect_job_ids(self, script, out, err):
        combined = (out or "") + "\n" + (err or "")
        run_log = os.path.join(os.path.dirname(script), "run.log")
        if os.path.isfile(run_log):
            try:
                with open(
                    run_log, "r", encoding="utf-8", errors="replace"
                ) as f:
                    combined += "\n" + f.read()
            except Exception:
                pass
        job_ids = set(re.findall(r"Job <(\d+)>", combined))
        with self._job_ids_lock:
            self._job_ids.update(job_ids)
        if self._stop_event.is_set():
            return
        for job_id in job_ids:
            subprocess.run(
                "bkill %s" % job_id, shell=True, capture_output=True
            )
            print(
                "\r[Cleanup] bkill job <%s> for %s" % (job_id, script),
                flush=True,
            )

    def _run_jobs(self, scripts, total_jobs):
        lock = threading.Lock()
        counters = {"started": 0, "done": 0}
        failed_scripts = []

        def execute_one(script):
            if self._stop_event.is_set():
                return script, -2, "stopped before start", ""
            proc = None
            try:
                if self._stop_event.is_set():
                    return script, -2, "stopped", ""
                with lock:
                    counters["started"] += 1
                    current = counters["started"]
                print(
                    "\r[Run %d/%d]: Begin %s" % (current, total_jobs, script),
                    flush=True,
                )
                proc = subprocess.Popen(
                    script,
                    shell=True,
                    executable="/bin/bash",
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    preexec_fn=os.setsid,
                )
                with self._proc_lock:
                    self._active_procs.add(proc)
                try:
                    out, err = proc.communicate()
                    ret = proc.returncode
                except Exception as e:
                    out, err, ret = "", str(e), -1
                finally:
                    with self._proc_lock:
                        self._active_procs.discard(proc)
                return script, ret, out, err
            except Exception as e:
                return script, -1, str(e), ""
            finally:
                if proc is not None and proc.poll() is None:
                    try:
                        proc.kill()
                    except Exception:
                        pass

        print(
            "\r==================== Start PEX Batch Run ====================",
            flush=True,
        )
        print(
            "\rTotal jobs: %d, Max concurrent bsub: %d"
            % (total_jobs, self.max_jobs),
            flush=True,
        )
        with ThreadPoolExecutor(max_workers=self.max_jobs) as executor:
            futures = {}
            for script in scripts:
                if self._stop_event.is_set():
                    break
                futures[executor.submit(execute_one, script)] = script
            for future in as_completed(futures):
                counters["done"] += 1
                done_count = counters["done"]
                script, ret, out, err = future.result()
                if ret == 0:
                    print(
                        "\r[Done %d/%d]: OK   %s"
                        % (done_count, total_jobs, script),
                        flush=True,
                    )
                elif ret == -2:
                    print(
                        "\r[Done %d/%d]: STOP %s"
                        % (done_count, total_jobs, script),
                        flush=True,
                    )
                else:
                    print(
                        "\r[Done %d/%d]: FAIL %s (ret=%s)"
                        % (done_count, total_jobs, script, ret),
                        flush=True,
                    )
                    failed_scripts.append(script)
                    if err:
                        print("\r  |- Error log: %s" % err[-500:], flush=True)
                    elif out:
                        print("\r  |- Stdout log: %s" % out[-500:], flush=True)
                self._collect_job_ids(script, out, err)
        return failed_scripts, counters["started"], counters["done"]

    def _do_batch_run(self):
        batch_start_time = datetime.now()
        self.runscript = []
        design_list = self._build_design_list()
        if not design_list:
            return

        result_dirs = set()
        for design in design_list:
            if self._stop_event.is_set():
                break
            sch_lib, sch_cell, sch_view, lay_lib, lay_cell, lay_view = design
            path_lib = self._path_lib(sch_lib, lay_lib)
            result_dirs.add(os.path.join(self.save_dir, path_lib, "result"))
            run_pex_file = self.create_run_pex_script(
                lay_lib=lay_lib,
                lay_cell=lay_cell,
                lay_view=lay_view,
                sch_lib=sch_lib,
                sch_cell=sch_cell,
                sch_view=sch_view,
            )
            if run_pex_file:
                self.runscript.append(run_pex_file)

        self.result_dirs = sorted(result_dirs)
        self._clean_result_dirs()
        total_jobs = len(self.runscript)
        if total_jobs == 0:
            print("[WARN] No valid jobs to run!", flush=True)
            return

        failed_scripts, started_count, done_count = self._run_jobs(
            self.runscript, total_jobs
        )
        batch_end_time = datetime.now()
        total_secs = (batch_end_time - batch_start_time).total_seconds()
        hours, remainder = divmod(int(total_secs), 3600)
        minutes, seconds = divmod(remainder, 60)

        if not self._stop_event.is_set():
            self._finalize_results(design_list)

        print(
            "\r=============================================================",
            flush=True,
        )
        print(
            "\r[SUMMARY] Start Time : %s"
            % batch_start_time.strftime("%Y-%m-%d %H:%M:%S"),
            flush=True,
        )
        print(
            "\r[SUMMARY] End Time   : %s"
            % batch_end_time.strftime("%Y-%m-%d %H:%M:%S"),
            flush=True,
        )
        print(
            "\r[SUMMARY] Total Time : %02d:%02d:%02d (%.1f seconds)"
            % (hours, minutes, seconds, total_secs),
            flush=True,
        )
        if self._stop_event.is_set():
            print(
                "\r[SUMMARY] Batch stopped by user. Started: %d, Done: %d."
                % (started_count, done_count),
                flush=True,
            )
        elif failed_scripts:
            print(
                "\r[SUMMARY] Total: %d, Failed: %d."
                % (total_jobs, len(failed_scripts)),
                flush=True,
            )
            print("\rFailed scripts list:", flush=True)
            for script in failed_scripts:
                print("\r  - %s" % script, flush=True)
        else:
            print(
                "\r[SUMMARY] All %d jobs completed successfully!" % total_jobs,
                flush=True,
            )

        if not self.result_dirs:
            print("\r[RESULT] No result directory generated.", flush=True)
        else:
            print("\r[RESULT] PEX result directories:", flush=True)
            for result_dir in self.result_dirs:
                print("\r  -> %s" % result_dir, flush=True)
                for name in ("correct.txt", "incorrect.txt"):
                    path = os.path.join(result_dir, name)
                    if os.path.isfile(path):
                        count = self._count_entries(path)
                        if count is not None:
                            print(
                                "\r     %-14s: %d entries" % (name, count),
                                flush=True,
                            )
        subprocess.run("stty sane", shell=True, capture_output=True)


class JwPexPage(QWidget):
    """PEX 配置页：参数收集、脚本运行与日志跟踪。

    所有外观均由应用级 QSS（对象名 pex_page / pexTabs / pexTabBar /
    pexGroup / hintLabel / logView / logPathEditor）统一控制。
    """

    pex_run_done = pyqtSignal(bool, str)
    pex_log_file_ready = pyqtSignal(str)
    pex_result_dirs_ready = pyqtSignal(list)

    TECH_LIBS = ("35HDBC", "35HFS")
    LAYER_MAPS = ("35HDBC.layermap", "35HFS.layermap", "gds.map")
    ALS_LOG_FILE = "/home/cad2/jianwenl/workspace/als_log/ALS_CAD.log"
    GLORY_MODULE_DIR = "/apps/cad/modulefiles/tools/glory"
    GLORY_FALLBACK_DIR = (
        "/rundata/lacaa/TV1_DBC_Virtuoso/simdir/finesim/workdir/jianwenl/"
        "simulation/current/glory_package/"
    )
    RCE_MODULE_DIR = "/apps/cad/modulefiles/tools/empyrean/rcexplore"
    RCE_FALLBACK_DIR = (
        "/rundata/lacaa/TV1_DBC_Virtuoso/simdir/finesim/workdir/jianwenl/"
        "simulation/current/rce_package/"
    )

    def __init__(self, ws=None, parent=None):
        super().__init__(parent)
        self.setObjectName("pex_page")
        self.ws = ws if ws is not None else getattr(parent, "ws", None)
        self.user = os.environ.get("USER", "")
        self.ex_tool = "gxrc"
        self.pex_root_path = ""

        self._pex_running = False
        self._user_stopped = False
        self._run_pex_job = None
        self._current_result_dirs = []
        self._suppress_cdl_gds_signal = False
        self._last_parsed_lvs_file = None
        self._pex_tool_inited = False
        self._loading_config = False

        self.lvs_option_buttons = {}
        self.corner_checkboxes = {}
        self.lib_name = ""
        self.cell_name = ""
        self.view_name = ""

        self._load_current_cellview()
        self.init_ui()
        self._setup_run_ui_param()

        self.pex_run_done.connect(self._on_pex_run_done)
        self.pex_log_file_ready.connect(self._on_log_file_ready)
        self.pex_result_dirs_ready.connect(self._on_result_dirs_ready)
        # 作业监控为只读观察者：直接订阅 PEX 自身信号，不跨页、不介入执行流程。
        self.pex_log_file_ready.connect(self.job_monitor.watch_log)
        self.pex_result_dirs_ready.connect(self.job_monitor.set_result_dirs)
        self.pex_run_done.connect(self.job_monitor.on_run_done)

    def _load_current_cellview(self):
        if JwPySkillApi is None:
            return
        try:
            api = JwPySkillApi(self.ws)
            cellview = api.geGetEditCellView()
            if cellview:
                self.lib_name = api.getSGq(cellview, "libName") or ""
                self.cell_name = api.getSGq(cellview, "cellName") or ""
                self.view_name = api.getSGq(cellview, "viewName") or ""
        except Exception:
            pass

    @staticmethod
    def _log_user_action(action):
        append_log_record(JwPexPage.ALS_LOG_FILE, action)

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        self.tab_widget = QTabWidget()
        self.tab_widget.setObjectName("pexTabs")
        tab_bar = self.tab_widget.tabBar()
        tab_bar.setObjectName("pexTabBar")
        tab_bar.setElideMode(Qt.ElideNone)
        tab_bar.setExpanding(False)
        tab_bar.setUsesScrollButtons(False)

        self.read_me_widget = QWidget()
        self.run_widget = QWidget()
        self.log_widget = QWidget()
        self.tab_widget.addTab(self.read_me_widget, "Read Me")
        self.tab_widget.addTab(self.run_widget, "Start Pex")
        self.tab_widget.addTab(self.log_widget, "Log")
        self.tab_widget.currentChanged.connect(self._on_tab_changed)
        main_layout.addWidget(self.tab_widget)

        self._setup_readme_ui()
        self._setup_run_ui()
        self._setup_log_ui()

    def _setup_readme_ui(self):
        layout = QVBoxLayout(self.read_me_widget)
        layout.setContentsMargins(10, 10, 10, 10)
        self.readme_view = JwReadmeView(
            parent=self.read_me_widget, show_toolbar=False
        )
        self.readme_view.set_markdown(PEX_README_MARKDOWN)
        layout.addWidget(self.readme_view)

    @staticmethod
    def _form_row(label_text, field, label_width=130):
        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel(label_text)
        label.setMinimumWidth(label_width)
        row.addWidget(label)
        row.addWidget(field, 1)
        return row

    @staticmethod
    def _radio_container(object_name, options, default, group, stretch=True):
        container = QWidget()
        container.setObjectName(object_name)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)
        # 让容器最小宽度随选项文本增长，窗口较窄时出现滚动条而不是截断文字。
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        for option in options:
            radio = QRadioButton(option)
            radio.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
            if option == default:
                radio.setChecked(True)
            group.addButton(radio)
            layout.addWidget(radio)
        if stretch:
            layout.addStretch()
        return container

    @staticmethod
    def _group(title, layout):
        group = QGroupBox(title)
        group.setObjectName("pexGroup")
        group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        group.setLayout(layout)
        return group

    def _setup_run_ui(self):
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(10, 10, 10, 10)
        scroll_layout.setSpacing(8)

        project_layout = QVBoxLayout()
        project_layout.setSpacing(10)
        project_layout.setContentsMargins(12, 12, 12, 0)

        self.project_name_editor = QLineEdit()
        self.project_ver_editor = QLineEdit()
        self.platform_name_editor = QLineEdit()
        project_row = QHBoxLayout()
        project_row.setSpacing(6)
        for text, editor, width in (
            ("Project:", self.project_name_editor, 130),
            ("Version:", self.project_ver_editor, 50),
            ("Platform:", self.platform_name_editor, 50),
        ):
            label = QLabel(text)
            label.setMinimumWidth(width)
            project_row.addWidget(label)
            project_row.addWidget(editor)
            if width == 130:
                project_row.addSpacing(30)
        project_layout.addLayout(project_row)

        editors = {}
        for prefix, caption in (("sch", "Sch"), ("lay", "Lay")):
            lib_editor = QLineEdit()
            cell_editor = QLineEdit()
            view_editor = QLineEdit("schematic" if prefix == "sch" else "layout")
            editors[prefix] = (lib_editor, cell_editor, view_editor)
            row = QHBoxLayout()
            row.setSpacing(6)
            for text, editor, placeholder, width in (
                ("%s Lib:" % caption, lib_editor, "%s library" % caption, 130),
                ("%s Cell:" % caption, cell_editor, "%s cell" % caption, 60),
                ("%s View:" % caption, view_editor, "", 60),
            ):
                editor.setPlaceholderText(placeholder)
                label = QLabel(text)
                label.setMinimumWidth(width)
                row.addWidget(label)
                row.addWidget(editor, 1)
                if width != 60:
                    row.addSpacing(20)
            project_layout.addLayout(row)
        (self.sch_lib_name_editor, self.sch_cell_name_editor,
         self.sch_view_name_editor) = editors["sch"]
        (self.lay_lib_name_editor, self.lay_cell_name_editor,
         self.lay_view_name_editor) = editors["lay"]

        self.cell_list_editor = QLineEdit()
        self.cell_list_editor.setPlaceholderText(
            "可选：cell list 文件路径。2列: lib cell | 3列: lib cell lay_view | "
            "6列: sch_lib sch_cell sch_view lay_lib lay_cell lay_view。"
            "留空则使用上方 Sch/Lay 行信息。"
        )
        self.cell_list_editor.textChanged.connect(self._on_cell_list_changed)
        project_layout.addLayout(
            self._form_row("Cell List:", self.cell_list_editor)
        )

        self.cdl_path_editor = QLineEdit()
        self.cdl_path_editor.setPlaceholderText(
            "可选：CDL 文件路径，填写则 Sch Cell 使用该 CDL 不再导出。"
        )
        self.cdl_path_editor.textChanged.connect(self._on_cdl_gds_path_changed)
        project_layout.addLayout(
            self._form_row("CDL Path:", self.cdl_path_editor)
        )

        self.gds_path_editor = QLineEdit()
        self.gds_path_editor.setPlaceholderText(
            "可选：GDS 文件路径，填写则 Lay Cell 使用该 GDS 不再导出。"
        )
        self.gds_path_editor.textChanged.connect(self._on_cdl_gds_path_changed)
        project_layout.addLayout(
            self._form_row("GDS Path:", self.gds_path_editor)
        )

        self.work_dir_editor = QLineEdit()
        project_layout.addLayout(
            self._form_row("Work Dir:", self.work_dir_editor)
        )
        self.save_dir_editor = QLineEdit()
        project_layout.addLayout(
            self._form_row("Save Dir:", self.save_dir_editor)
        )
        scroll_layout.addWidget(self._group("Project Information", project_layout))

        file_layout = QVBoxLayout()
        file_layout.setSpacing(10)
        file_layout.setContentsMargins(12, 12, 12, 0)
        self.include_file_editor = QLineEdit()
        file_layout.addLayout(
            self._form_row("Include File:", self.include_file_editor)
        )
        self.layer_map_editor = QLineEdit()
        file_layout.addLayout(
            self._form_row("Layer Map:", self.layer_map_editor)
        )
        scroll_layout.addWidget(self._group("File Configuration", file_layout))

        rule_layout = QVBoxLayout()
        rule_layout.setSpacing(10)
        rule_layout.setContentsMargins(12, 12, 12, 0)
        self.lvs_rule_editor = QLineEdit()
        self.lvs_rule_editor.textChanged.connect(self.lvs_path_changed_callback)
        rule_layout.addLayout(self._form_row("LVS Rule:", self.lvs_rule_editor))

        self.virtual_connect_group = QButtonGroup(self)
        virtual_connect_widget = self._radio_container(
            "virtual_connect_widget",
            ["YES", "NO"],
            "NO",
            self.virtual_connect_group,
            stretch=False,
        )
        virtual_connect_layout = virtual_connect_widget.layout()
        virtual_connect_layout.addSpacing(20)
        virtual_connect_layout.addWidget(QLabel("Virtual Name:"))
        self.virtual_name_editor = QLineEdit("VDD VSS")
        self.virtual_name_editor.setPlaceholderText(
            'options/可选项, 输入 ? 打开lvs文件里面开关'
            '//VIRTUAL CONNECT NAME "?"'
        )
        virtual_connect_layout.addWidget(self.virtual_name_editor, 1)
        rule_layout.addLayout(
            self._form_row("Virtual Connect:", virtual_connect_widget)
        )

        self.text_depth_group = QButtonGroup(self)
        text_depth_widget = self._radio_container(
            "text_depth_widget",
            ["None", "PRIMARY", "ALL"],
            "None",
            self.text_depth_group,
            stretch=False,
        )
        text_depth_hint = QLabel(
            "识别不到pin的情况/short pin的情况: PRIMARY(顶层pin) | "
            "ALL (深层pin)"
        )
        text_depth_hint.setObjectName("hintLabel")
        text_depth_hint.setWordWrap(True)
        text_depth_widget.layout().addWidget(text_depth_hint)
        text_depth_widget.layout().addStretch()
        rule_layout.addLayout(
            self._form_row("Text Depth:", text_depth_widget)
        )
        scroll_layout.addWidget(self._group("LVS File", rule_layout))

        self.lvs_option_group = QGroupBox("LVS Options")
        self.lvs_option_group.setObjectName("pexGroup")
        self.lvs_option_group.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Preferred
        )
        lvs_option_outer = QVBoxLayout(self.lvs_option_group)
        lvs_option_outer.setContentsMargins(12, 12, 12, 12)
        lvs_option_outer.setSpacing(4)
        self.lvs_option_scroll = QScrollArea()
        self.lvs_option_scroll.setWidgetResizable(True)
        self.lvs_option_scroll.setMinimumHeight(160)
        self.lvs_option_scroll.setMaximumHeight(280)
        self.lvs_option_content = QWidget()
        self.lvs_option_content.setObjectName("lvs_option_content")
        self.lvs_option_layout = QVBoxLayout(self.lvs_option_content)
        self.lvs_option_layout.setContentsMargins(6, 6, 6, 6)
        self.lvs_option_layout.setSpacing(6)
        self._lvs_option_placeholder = QLabel(
            "加载 LVS 文件, 自动获取options (LVS option设置支持联系高岩)\n"
            "1. DNW_pin/NW_pin/PW_pin 丢失（其实是不建议在well上打pin的）"
            "=> 设置 #DEFINE ENABLE_WELL_TEXT TRUE"
        )
        self._lvs_option_placeholder.setObjectName("hintLabel")
        self._lvs_option_placeholder.setWordWrap(True)
        self.lvs_option_layout.addWidget(self._lvs_option_placeholder)
        self.lvs_option_layout.addStretch()
        self.lvs_option_scroll.setWidget(self.lvs_option_content)
        lvs_option_outer.addWidget(self.lvs_option_scroll)
        scroll_layout.addWidget(self.lvs_option_group)

        cmd_layout = QVBoxLayout()
        cmd_layout.setSpacing(10)
        cmd_layout.setContentsMargins(12, 12, 12, 0)
        self.pex_tool_group = QButtonGroup(self)
        pex_tool_widget = self._radio_container(
            "pex_tool_widget",
            ["gxrc", "rce"],
            "gxrc",
            self.pex_tool_group,
        )
        self.pex_tool_group.buttonToggled.connect(
            lambda *_: self.pex_tool_changed_callback()
        )
        cmd_layout.addLayout(
            self._form_row("PEX Tool:", pex_tool_widget)
        )

        self.pex_path_editor = QLineEdit()
        self.pex_path_editor.textChanged.connect(
            self.pex_path_changed_callback
        )
        cmd_layout.addLayout(self._form_row("PEX Path:", self.pex_path_editor))

        self.query_editor = QLineEdit()
        cmd_layout.addLayout(self._form_row("Query File:", self.query_editor))
        self.cmd_editor = QLineEdit()
        cmd_layout.addLayout(self._form_row("Cmd File:", self.cmd_editor))
        self.mapping_editor = QLineEdit()
        cmd_layout.addLayout(
            self._form_row("Mapping File:", self.mapping_editor)
        )
        self.pin_editor = QLineEdit()
        cmd_layout.addLayout(self._form_row("Pin File:", self.pin_editor))
        self.hcell_file_editor = QLineEdit()
        cmd_layout.addLayout(
            self._form_row("Hcell File:", self.hcell_file_editor)
        )

        self.corner_list_widget = QWidget()
        self.corner_list_widget.setObjectName("corner_list_widget")
        self.corner_list_layout = QHBoxLayout(self.corner_list_widget)
        self.corner_list_layout.setContentsMargins(0, 0, 0, 0)
        self.corner_list_layout.setSpacing(15)
        self.temperature_editor = QLineEdit()
        self.extract_cmd_editor = QLineEdit("gxrc")

        self.release_note_editor = QLineEdit()
        self.release_note_editor.setReadOnly(True)
        self.release_note_editor.setPlaceholderText(
            "Auto-detected from PEX Path (release.note)"
        )
        self.btn_open_release_note = QPushButton("Open")
        self.btn_open_release_note.setFixedWidth(80)
        self.btn_open_release_note.clicked.connect(self._open_release_note)
        release_note_row = QHBoxLayout()
        release_note_row.setSpacing(6)
        release_note_label = QLabel("Release Note:")
        release_note_label.setMinimumWidth(130)
        release_note_row.addWidget(release_note_label)
        release_note_row.addWidget(self.release_note_editor, 1)
        release_note_row.addWidget(self.btn_open_release_note)
        cmd_layout.addLayout(release_note_row)
        scroll_layout.addWidget(self._group("PEX File", cmd_layout))

        param_layout = QVBoxLayout()
        param_layout.setSpacing(10)
        param_layout.setContentsMargins(12, 12, 12, 0)
        param_layout.addLayout(
            self._form_row("Corner Section:", self.corner_list_widget)
        )
        param_layout.addLayout(
            self._form_row("Temperature:", self.temperature_editor)
        )
        param_layout.addLayout(
            self._form_row("Extract Cmd:", self.extract_cmd_editor)
        )

        self.power_extract_group = QButtonGroup(self)
        power_extract_widget = self._radio_container(
            "power_extract_widget",
            ["YES", "NO"],
            "YES",
            self.power_extract_group,
        )
        param_layout.addLayout(
            self._form_row("Power Extract:", power_extract_widget)
        )
        self.power_nets_editor = QLineEdit(
            "VSS SAVSS* *gnd* *GND* *VSS* *vss* VDD SAVDD* *VDD* *VCC* *vcc* "
            "*vdd* VPP VBB *VPP* *VBB*"
        )
        param_layout.addLayout(
            self._form_row("Power Nets:", self.power_nets_editor)
        )

        self.extract_mode_group = QButtonGroup(self)
        extract_mode_widget = self._radio_container(
            "extract_mode_widget",
            ["RC"],
            "RC",
            self.extract_mode_group,
        )
        param_layout.addLayout(
            self._form_row("Extract Mode:", extract_mode_widget)
        )

        self.couple_mode_group = QButtonGroup(self)
        couple_mode_widget = self._radio_container(
            "couple_mode_widget",
            ["NO", "YES"],
            "NO",
            self.couple_mode_group,
        )
        param_layout.addLayout(
            self._form_row("Couple Mode:", couple_mode_widget)
        )
        self.couple_abs_threshold_editor = QLineEdit("1.00E-17")
        param_layout.addLayout(
            self._form_row(
                "Couple Abs Threshold:", self.couple_abs_threshold_editor
            )
        )
        self.couple_rel_threshold_editor = QLineEdit("0.001")
        param_layout.addLayout(
            self._form_row(
                "Couple Rel Threshold:", self.couple_rel_threshold_editor
            )
        )
        scroll_layout.addWidget(self._group("PEX Option", param_layout))

        job_layout = QVBoxLayout()
        job_layout.setSpacing(10)
        job_layout.setContentsMargins(12, 12, 12, 0)
        self.queue_editor = QLineEdit("pv_lacaa")
        self.max_jobs_editor = QLineEdit("60")
        job_row = QHBoxLayout()
        job_row.setSpacing(6)
        queue_label = QLabel("Queue:")
        queue_label.setMinimumWidth(130)
        max_jobs_label = QLabel("Max Jobs:")
        max_jobs_label.setMinimumWidth(60)
        job_row.addWidget(queue_label)
        job_row.addWidget(self.queue_editor, 1)
        job_row.addSpacing(30)
        job_row.addWidget(max_jobs_label)
        job_row.addWidget(self.max_jobs_editor, 1)
        job_layout.addLayout(job_row)
        self.calibre_tool_editor = QLineEdit(
            "module load ds/calibre/2023.3_14"
        )
        job_layout.addLayout(
            self._form_row("Calibre Tool:", self.calibre_tool_editor)
        )
        self.extract_tool_editor = QLineEdit()
        job_layout.addLayout(
            self._form_row("Extract Tool:", self.extract_tool_editor)
        )
        scroll_layout.addWidget(
            self._group("Job and Tool Configuration", job_layout)
        )

        scroll_layout.addStretch()
        self.scroll.setWidget(scroll_content)
        main_layout.addWidget(self.scroll)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        btn_layout.setContentsMargins(0, 0, 15, 0)
        self.btn_load = QPushButton("Load")
        self.btn_load.setFixedWidth(100)
        self.btn_load.clicked.connect(self.load_config_callback)
        self.btn_save = QPushButton("Save")
        self.btn_save.setFixedWidth(100)
        self.btn_save.clicked.connect(self.save_config_callback)
        self.btn_run = QPushButton("Run")
        self.btn_run.setFixedWidth(100)
        self.btn_run.setObjectName("primaryBtn")
        self.btn_run.clicked.connect(self.run_callback)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_load)
        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_run)
        main_layout.addLayout(btn_layout)

        self.run_widget.setLayout(main_layout)

    def _setup_log_ui(self):
        layout = QVBoxLayout(self.log_widget)
        layout.setContentsMargins(10, 10, 10, 10)
        # Log 标签页 = 作业监控（色块网格 + 阶段进度）+ 原始日志 tail，
        # 上下可拖拽分隔；监控只观察 PEX 自身的日志/结果目录。
        splitter = QSplitter(Qt.Vertical)
        splitter.setObjectName("pexLogSplitter")
        self.job_monitor = JwJobMonitor(splitter)
        self.log_view_widget = JwLogView(splitter)
        self.log_view_widget.add_action_button(
            "Open Result", self._open_result_dir
        )
        splitter.addWidget(self.job_monitor)
        splitter.addWidget(self.log_view_widget)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter)

    def _on_log_file_ready(self, path):
        self.log_view_widget.watch_file(path)
        self.tab_widget.setCurrentWidget(self.log_widget)

    def _on_result_dirs_ready(self, dirs):
        self._current_result_dirs = [
            path for path in (dirs or []) if os.path.isdir(path)
        ]

    def _open_result_dir(self):
        dirs = [
            path for path in self._current_result_dirs if os.path.isdir(path)
        ]
        if not dirs and self._run_pex_job is not None:
            dirs = [
                path
                for path in getattr(self._run_pex_job, "result_dirs", [])
                if os.path.isdir(path)
            ]
        if not dirs:
            QMessageBox.information(
                self, "Info", "Result directory has not been generated yet."
            )
            return
        try:
            open_file(dirs[0])
        except Exception as e:
            QMessageBox.warning(
                self, "Warning", "Cannot open result directory: %s" % e
            )

    def _open_release_note(self):
        path = (self.release_note_editor.text() or "").strip()
        if not path or not os.path.isfile(path):
            QMessageBox.information(
                self,
                "Info",
                "Release note file not found under current PEX Path.",
            )
            return
        try:
            open_file(path)
        except Exception as e:
            QMessageBox.warning(
                self, "Warning", "Cannot open release note: %s" % e
            )

    @staticmethod
    def _clear_silently(editor):
        if editor.text():
            editor.blockSignals(True)
            editor.clear()
            editor.blockSignals(False)

    def _on_cell_list_changed(self, text):
        if self._suppress_cdl_gds_signal or self._loading_config:
            return
        if not (text or "").strip():
            return
        self._suppress_cdl_gds_signal = True
        try:
            self._clear_silently(self.cdl_path_editor)
            self._clear_silently(self.gds_path_editor)
        finally:
            self._suppress_cdl_gds_signal = False
        print(
            "[INFO] Cell List provided, CDL Path / GDS Path cleared.",
            flush=True,
        )

    def _on_cdl_gds_path_changed(self, text):
        if self._suppress_cdl_gds_signal or self._loading_config:
            return
        if not (text or "").strip():
            return
        self._suppress_cdl_gds_signal = True
        try:
            self._clear_silently(self.cell_list_editor)
        finally:
            self._suppress_cdl_gds_signal = False
        print(
            "[INFO] CDL/GDS Path provided, Cell List cleared.", flush=True
        )

    def parse_lvs_defines(self, lvs_file):
        result = {}
        if not lvs_file or not os.path.isfile(lvs_file):
            return result
        try:
            with open(
                lvs_file, "r", encoding="latin-1", errors="replace"
            ) as f:
                for line in f:
                    match = LVS_DEFINE_RE.match(line)
                    if not match:
                        continue
                    name, value, choices_str = match.groups()
                    if choices_str:
                        choices = [
                            choice.strip()
                            for choice in choices_str.split("/")
                            if choice.strip()
                        ]
                    else:
                        choices = []
                    if not choices:
                        choices = [value]
                    seen = set()
                    choices = [
                        choice
                        for choice in choices
                        if not (choice in seen or seen.add(choice))
                    ]
                    result[name] = {"value": value, "choices": choices}
        except Exception as e:
            print("[WARN] Failed to parse LVS defines: %s" % e)
        return result

    def lvs_path_changed_callback(self):
        if self._loading_config:
            return
        lvs_file = self.lvs_rule_editor.text()
        if not lvs_file or not os.path.isfile(lvs_file):
            return
        if lvs_file == self._last_parsed_lvs_file:
            return
        self._last_parsed_lvs_file = lvs_file
        try:
            defines = self.parse_lvs_defines(lvs_file)
            self.build_lvs_option_ui(defines)
            self.set_text_depth(self.parse_text_depth_from_lvs(lvs_file))
            print(
                "[INFO] Parsed %d LVS options from: %s"
                % (len(defines), lvs_file),
                flush=True,
            )
        except Exception as e:
            print("[WARN] Failed to parse LVS file: %s" % e, flush=True)

    def _clear_lvs_option_ui(self):
        if not hasattr(self, "lvs_option_layout"):
            return
        self.lvs_option_buttons.clear()
        while self.lvs_option_layout.count():
            item = self.lvs_option_layout.takeAt(0)
            widget = item.widget()
            if widget is None:
                continue
            if widget is self._lvs_option_placeholder:
                widget.setParent(None)
            else:
                widget.deleteLater()

    def build_lvs_option_ui(self, options):
        if not hasattr(self, "lvs_option_layout"):
            return
        self._clear_lvs_option_ui()
        filtered = {
            name: info
            for name, info in (options or {}).items()
            if str(name).upper() not in LVS_OPTION_EXCLUDED
        }
        if not filtered:
            self.lvs_option_layout.addWidget(self._lvs_option_placeholder)
            self.lvs_option_layout.addStretch()
            return

        grid_widget = QWidget()
        grid_widget.setObjectName("lvs_option_grid")
        grid = QGridLayout(grid_widget)
        grid.setContentsMargins(4, 4, 4, 4)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(10)
        for row, (name, info) in enumerate(filtered.items()):
            label = QLabel("%d. %s:" % (row + 1, name))
            label.setMinimumWidth(260)
            label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            grid.addWidget(label, row, 0)

            group = QButtonGroup(self)
            current_value = (info.get("value") or "").strip().upper()
            original_value = info.get("value")
            for column, choice in enumerate(info["choices"], start=1):
                wrapper = QWidget()
                wrapper.setObjectName("lvs_option_rb_wrapper")
                wrapper.setMinimumWidth(150)
                wrapper.setSizePolicy(
                    QSizePolicy.Minimum, QSizePolicy.Fixed
                )
                wrapper_layout = QHBoxLayout(wrapper)
                wrapper_layout.setContentsMargins(0, 0, 0, 0)
                wrapper_layout.setSpacing(0)
                wrapper_layout.setAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                )
                radio = QRadioButton(choice)
                if choice.strip().upper() == current_value:
                    radio.setChecked(True)
                wrapper_layout.addWidget(radio)
                wrapper_layout.addStretch()
                grid.addWidget(
                    wrapper,
                    row,
                    column,
                    Qt.AlignLeft | Qt.AlignVCenter,
                )
                group.addButton(radio)
            self.lvs_option_buttons[name] = {
                "group": group,
                "value": original_value,
                "orig_value": original_value,
            }
        grid.setColumnStretch(0, 0)
        for column in range(1, 20):
            grid.setColumnStretch(column, 1)
        self.lvs_option_layout.addWidget(grid_widget)
        self.lvs_option_layout.addStretch()

    def get_lvs_options(self):
        result = {}
        for name, info in self.lvs_option_buttons.items():
            button = info["group"].checkedButton()
            if button is not None:
                result[name] = button.text()
            elif info.get("value"):
                result[name] = info["value"]
        return result

    def get_text_depth(self):
        button = self.text_depth_group.checkedButton()
        return button.text() if button else "None"

    def set_text_depth(self, mode):
        if not mode:
            return
        target = str(mode).strip().upper()
        for button in self.text_depth_group.buttons():
            if button.text().upper() == target:
                button.setChecked(True)
                return

    def parse_text_depth_from_lvs(self, lvs_file):
        if not lvs_file or not os.path.isfile(lvs_file):
            return "None"
        has_primary = False
        has_all = False
        try:
            with open(
                lvs_file, "r", encoding="latin-1", errors="replace"
            ) as f:
                for line in f:
                    if line.lstrip().startswith("//"):
                        continue
                    line_no_comment = re.sub(r"//.*$", "", line)
                    match = re.match(
                        r"^\s*TEXT\s+DEPTH\s+(\S+)",
                        line_no_comment,
                        re.IGNORECASE,
                    )
                    if match:
                        value = match.group(1).strip().upper()
                        if value == "ALL":
                            has_all = True
                        elif value == "PRIMARY":
                            has_primary = True
                    match = re.match(
                        r"^\s*PORT\s+DEPTH\s+(\S+)",
                        line_no_comment,
                        re.IGNORECASE,
                    )
                    if match and match.group(1).strip().upper() == "ALL":
                        has_all = True
        except Exception as e:
            print(
                "[WARN] Failed to parse TEXT DEPTH from LVS: %s" % e,
                flush=True,
            )
        if has_all:
            return "ALL"
        if has_primary:
            return "PRIMARY"
        return "None"

    def _init_run_environment(self):
        """读取当前设计环境，返回 (platform, project, version, work_dir)。"""
        if self.ws is not None:
            try:
                proj = self.ws["getShellEnvVar"]("PROJ_NAME")
                ver = self.ws["getShellEnvVar"]("Ver")
                work_dir = self.ws["getWorkingDir"]()
                return "virtuoso", proj, ver, work_dir
            except Exception as e:
                print(
                    "[WARN] Failed to read Workspace info: %s" % e, flush=True
                )
        try:
            import pyAether  # noqa: F401
        except ImportError:
            return None
        return (
            "aether",
            os.getenv("PROJ_NAME"),
            os.getenv("Ver"),
            os.getcwd(),
        )

    def _setup_run_ui_param(self):
        env = self._init_run_environment()
        if env is not None:
            platform, proj, ver, work_dir = env
            ver = ver or ""
            self.pex_root_path = (
                "/apps/imctf/cad/runset/%s/%s/current" % (proj, ver.lower())
            )
            for editor, value in (
                (self.project_name_editor, proj),
                (self.project_ver_editor, ver),
                (self.platform_name_editor, platform),
                (self.work_dir_editor, work_dir),
            ):
                editor.setText(value or "")
                editor.setReadOnly(True)
            save_prefix = (
                "pex*%s" % self.ex_tool
                if platform == "virtuoso"
                else "pex_%s" % self.ex_tool
            )
            self.save_dir_editor.setText(
                "/proj/%s/%s/ver/%s/%s" % (proj, ver, save_prefix, self.user)
            )
            self._apply_tech_defaults(proj, ver)
        self._apply_cellview_names()

    def _apply_tech_defaults(self, proj, ver):
        libs_path = "/proj/%s/%s/libs" % (proj, ver)
        include_file = None
        if "DBC" in ver:
            include_file = (
                "%s/calibre_empty_subckt_DBC.sp" % self.pex_root_path
            )
        elif "FS" in ver:
            include_file = (
                "%s/calibre_empty_subckt_FS.sp" % self.pex_root_path
            )
        if include_file:
            self.include_file_editor.setText(include_file)

        tech_lib = next(
            (
                os.path.join(libs_path, name)
                for name in self.TECH_LIBS
                if os.path.exists(os.path.join(libs_path, name))
            ),
            None,
        )
        if not tech_lib:
            return
        layer_map = next(
            (
                os.path.join(tech_lib, name)
                for name in self.LAYER_MAPS
                if os.path.exists(os.path.join(tech_lib, name))
            ),
            None,
        )
        if layer_map:
            self.layer_map_editor.setText(layer_map)

    def _apply_cellview_names(self):
        if not hasattr(self, "sch_lib_name_editor"):
            return
        self.sch_lib_name_editor.setText(self.lib_name or "")
        self.sch_cell_name_editor.setText(self.cell_name or "")
        self.lay_lib_name_editor.setText(self.lib_name or "")
        self.lay_cell_name_editor.setText(self.cell_name or "")

        current_view = (self.view_name or "").strip()
        lower = current_view.lower()
        if "lay" in lower:
            self.lay_view_name_editor.setText(current_view)
            self.sch_view_name_editor.setText("schematic")
        elif "sch" in lower:
            self.sch_view_name_editor.setText(current_view)
            self.lay_view_name_editor.setText("layout")
        else:
            self.sch_view_name_editor.setText("schematic")
            self.lay_view_name_editor.setText(current_view or "layout")

    def pex_tool_changed_callback(self):
        button = self.pex_tool_group.checkedButton()
        if button is None:
            return
        mode = button.text()
        current_save = self.save_dir_editor.text()
        if mode == "rce" and "pex_gxrc" in current_save:
            self.save_dir_editor.setText(
                current_save.replace("pex_gxrc", "pex_rce")
            )

        if mode == "gxrc":
            self.extract_cmd_editor.setText("gxrc")
            lpe_dir = os.path.join(self.pex_root_path, "lpe_gxrc")
            subfolder_key = "gloryex"
        else:
            self.extract_cmd_editor.setText("empExtract")
            lpe_dir = os.path.join(self.pex_root_path, "lpe_rce")
            subfolder_key = "rce"
        if not os.path.exists(lpe_dir):
            return

        lvs_path = next(
            (
                os.path.join(lpe_dir, name)
                for name in os.listdir(lpe_dir)
                if os.path.isfile(os.path.join(lpe_dir, name))
                and name.endswith(".lvs")
            ),
            None,
        )
        if lvs_path:
            self.lvs_rule_editor.setText(lvs_path)

        pex_version_path = self._get_latest_subfolder(lpe_dir, subfolder_key)
        if not pex_version_path:
            return
        tech_lib_path = "/proj/%s/%s/libs" % (
            self.project_name_editor.text(),
            self.project_ver_editor.text(),
        )
        if not os.path.exists(tech_lib_path):
            return
        lib_items = os.listdir(tech_lib_path)

        def version_dir(name):
            return os.path.join(pex_version_path, name)

        if "35HDBC" in lib_items and os.path.exists(version_dir("DBC")):
            self.pex_path_editor.setText(version_dir("DBC"))
        elif "35HFS" in lib_items and os.path.exists(version_dir("FS")):
            self.pex_path_editor.setText(version_dir("FS"))

    @staticmethod
    def _get_latest_subfolder(parent_dir, prefix):
        if not os.path.isdir(parent_dir):
            return None
        candidates = [
            os.path.join(parent_dir, name)
            for name in os.listdir(parent_dir)
            if os.path.isdir(os.path.join(parent_dir, name))
            and name.lower().startswith(prefix.lower())
        ]
        return sorted(candidates)[-1] if candidates else None

    def _on_tab_changed(self, index=None):
        if self._pex_tool_inited:
            return
        if index is None:
            index = self.tab_widget.currentIndex()
        if self.tab_widget.widget(index) is self.run_widget:
            self._pex_tool_inited = True
            self.pex_tool_changed_callback()

    def set_pex_tool(self, mode):
        if not mode:
            return
        mode_lower = mode.lower()
        for button in self.pex_tool_group.buttons():
            if button.text().lower() == mode_lower:
                if not button.isChecked():
                    button.blockSignals(True)
                    button.setChecked(True)
                    button.blockSignals(False)
                return

    def _select_pex_tool(self, mode, save_dir_name):
        self.extract_cmd_editor.setText(
            "gxrc" if mode == "gxrc" else "empExtract"
        )
        self.set_pex_tool(mode)
        self.save_dir_editor.setText(
            "/proj/%s/%s/ver/%s/%s"
            % (
                self.project_name_editor.text(),
                self.project_ver_editor.text(),
                save_dir_name,
                self.user,
            )
        )

    def pex_path_changed_callback(self):
        if self._loading_config:
            return
        pex_path = self.pex_path_editor.text()
        release_note = "%s/release.note" % pex_path
        release_info = self.read_release_note_file(release_note)
        if os.path.isfile(release_note):
            self.release_note_editor.setText(release_note)
            self.release_note_editor.setToolTip(release_note)
            self.release_note_editor.setCursorPosition(0)
        else:
            self.release_note_editor.setText("")
            self.release_note_editor.setToolTip("")

        if not os.path.exists(pex_path):
            return
        lower = pex_path.lower()
        if "glory" in lower or "gxrc" in lower:
            self._select_pex_tool("gxrc", "pex_gxrc")
            version = self.check_glory_version(release_info["tool_version"])
            if version:
                self.extract_tool_editor.setText("module load glory/%s" % version)
        elif "rce" in lower:
            self._select_pex_tool("rce", "pex_rce")
            version = self.check_rce_version(release_info["tool_version"])
            if version:
                self.extract_tool_editor.setText(
                    "module load empyrean/rcexplore/%s" % version
                )

        self._populate_cci_files(pex_path)
        cmd_file = self.cmd_editor.text()
        cmd_info = {}
        if os.path.exists(cmd_file) and (
            "glory" in lower or "gxrc" in lower
        ):
            cmd_info = self.read_glory_cmd_get_value(cmd_file)
        if cmd_info:
            self.set_couple_mode(cmd_info.get("MODE"))
            if cmd_info.get("ABS_THRESHOLD"):
                self.couple_abs_threshold_editor.setText(
                    cmd_info["ABS_THRESHOLD"]
                )
            if cmd_info.get("REL_THRESHOLD"):
                self.couple_rel_threshold_editor.setText(
                    cmd_info["REL_THRESHOLD"]
                )
            self.set_couple_mode_readonly(True)
            self.set_power_mode(cmd_info.get("EXT_POWER"))
            self.set_extract_mode(cmd_info.get("EXT_MODE"))
        else:
            self.set_couple_mode_readonly(False)

        lvs_file = self.lvs_rule_editor.text()
        if os.path.exists(lvs_file):
            lvs_name = os.path.basename(lvs_file)
            if not release_info["lvs_version"]:
                QMessageBox.information(
                    self,
                    "ERROR",
                    "release note is not find, release note file name must be "
                    "release.note!",
                )
                return
            if lvs_name != release_info["lvs_version"]:
                QMessageBox.information(
                    self,
                    "ERROR",
                    "lvs version and pex version is not match!",
                )
                return

        if "glory" in lower or "gxrc" in lower:
            captab_path = os.path.join(pex_path, "CAPTAB")
        elif "rce" in lower:
            captab_path = os.path.join(pex_path, "TABLE")
        else:
            return
        if os.path.exists(captab_path):
            self.refresh_corner_checkboxes(captab_path)
        else:
            QMessageBox.information(
                self, "ERROR", "%s is not existed!" % captab_path
            )

    def _populate_cci_files(self, pex_path):
        cci_path = os.path.join(pex_path, "CCI_Flow_for_CUI")
        if not os.path.isdir(cci_path):
            return
        for file_name in os.listdir(cci_path):
            if file_name.startswith("."):
                continue
            file_path = os.path.join(cci_path, file_name)
            if not os.path.isfile(file_path):
                continue
            lower_name = file_name.lower()
            if "pin" in lower_name:
                self.pin_editor.setText(file_path)
            elif "map" in lower_name:
                self.mapping_editor.setText(file_path)
            elif "query" in lower_name:
                self.query_editor.setText(file_path)
            elif "hcell" in lower_name:
                self.hcell_file_editor.setText(file_path)
            elif "cmd" in lower_name and "query" not in lower_name:
                self.cmd_editor.setText(file_path)

    @staticmethod
    def _check_tool_version(
        release_note_version, primary_dir, fallback_dir
    ):
        if not release_note_version:
            return None
        version_lower = release_note_version.lower()
        for directory in (primary_dir, fallback_dir):
            if not os.path.isdir(directory):
                continue
            for file_name in os.listdir(directory):
                file_path = os.path.join(directory, file_name)
                if not os.path.isfile(file_path) or file_name.startswith("."):
                    continue
                if file_name.lower() in version_lower:
                    return file_name
        return None

    def check_glory_version(self, release_note_version):
        return self._check_tool_version(
            release_note_version,
            self.GLORY_MODULE_DIR,
            self.GLORY_FALLBACK_DIR,
        )

    def check_rce_version(self, release_note_version):
        return self._check_tool_version(
            release_note_version,
            self.RCE_MODULE_DIR,
            self.RCE_FALLBACK_DIR,
        )

    def _clear_corner_checkboxes(self):
        self.corner_checkboxes.clear()
        while self.corner_list_layout.count():
            item = self.corner_list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def refresh_corner_checkboxes(self, captab_path):
        self._clear_corner_checkboxes()
        if not os.path.isdir(captab_path):
            return
        corners = sorted(
            {
                name.split(".")[0]
                for name in os.listdir(captab_path)
                if os.path.isfile(os.path.join(captab_path, name))
                and "." in name
                and not name.startswith(".")
            }
        )
        self.corner_checkboxes = {}
        for index, corner in enumerate(corners):
            checkbox = QCheckBox(corner)
            self.corner_list_layout.addWidget(checkbox)
            self.corner_checkboxes[corner] = checkbox
            if (index + 1) % 4 == 0:
                self.corner_list_layout.addStretch()
        self.corner_list_layout.addStretch()

    def get_corner_list(self):
        return " ".join(
            name
            for name, checkbox in self.corner_checkboxes.items()
            if checkbox.isChecked()
        )

    @staticmethod
    def _set_radio_value(group, value):
        if not value:
            return
        target = str(value).strip().upper()
        for button in group.buttons():
            if button.text().upper() == target:
                button.setChecked(True)
                return

    def set_couple_mode(self, mode):
        self._set_radio_value(self.couple_mode_group, mode)

    def set_power_mode(self, mode):
        self._set_radio_value(self.power_extract_group, mode)

    def set_extract_mode(self, mode):
        self._set_radio_value(self.extract_mode_group, mode)

    def set_couple_mode_readonly(self, readonly):
        for button in self.couple_mode_group.buttons():
            button.setEnabled(not readonly)
        for editor in (
            self.couple_abs_threshold_editor,
            self.couple_rel_threshold_editor,
        ):
            editor.setReadOnly(readonly)
            editor.setEnabled(not readonly)

    def read_glory_cmd_get_value(self, cmd_file):
        result = {}
        if not os.path.isfile(cmd_file):
            return result
        try:
            with open(
                cmd_file, "r", encoding="utf-8", errors="replace"
            ) as f:
                for line in f:
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    if stripped.startswith("COUPLE_TO_GROUND"):
                        body = stripped[len("COUPLE_TO_GROUND"):].strip()
                        if body.startswith("{"):
                            body = body[1:]
                        if body.endswith("}"):
                            body = body[:-1]
                        parts = body.split()
                        if len(parts) >= 2:
                            result[parts[0]] = parts[1]
                    elif stripped.startswith(
                        ("EXT_MODE", "EXT_POWER")
                    ):
                        parts = stripped.split()
                        if len(parts) >= 2:
                            result[parts[0]] = parts[1]
        except Exception as e:
            print("[WARN] Failed to read cmd file %s: %s" % (cmd_file, e))
        return result

    def read_release_note_file(self, release_note_file):
        result = {"lvs_version": None, "tool_version": None}
        if not (
            os.path.isfile(release_note_file)
            and os.path.basename(release_note_file).endswith("release.note")
        ):
            return result
        with open(
            release_note_file, "r", encoding="utf-8", errors="replace"
        ) as f:
            for line in f:
                new_line = line.strip()
                if ":" not in new_line:
                    continue
                if new_line.lower().startswith("lvs version:"):
                    result["lvs_version"] = new_line.split(":", 1)[1].strip()
                elif new_line.lower().startswith("tool version:"):
                    result["tool_version"] = new_line.split(":", 1)[1].strip()
        return result

    def read_corner_file(self, corner_file):
        result = {}
        if not (
            os.path.isfile(corner_file)
            and os.path.basename(corner_file) == "corner_file"
        ):
            return result
        with open(
            corner_file, "r", encoding="utf-8", errors="replace"
        ) as f:
            for line in f:
                new_line = line.strip()
                if ":" in new_line:
                    key = new_line.split(":", 1)[0].strip()
                    value = new_line.split(":", 1)[1].strip()
                elif new_line.count(" ") >= 1:
                    key, value = new_line.split(" ", 1)
                    key = key.strip()
                    value = value.strip()
                else:
                    continue
                if key and value:
                    result[key] = value
        return result

    def _collect_config(self):
        return {
            "Project": self.project_name_editor.text(),
            "Version": self.project_ver_editor.text(),
            "Platform": self.platform_name_editor.text(),
            "Sch Lib": self.sch_lib_name_editor.text(),
            "Sch Cell": self.sch_cell_name_editor.text(),
            "Sch View": self.sch_view_name_editor.text(),
            "Lay Lib": self.lay_lib_name_editor.text(),
            "Lay Cell": self.lay_cell_name_editor.text(),
            "Lay View": self.lay_view_name_editor.text(),
            "Cell List": self.cell_list_editor.text(),
            "CDL Path": self.cdl_path_editor.text(),
            "GDS Path": self.gds_path_editor.text(),
            "Work Dir": self.work_dir_editor.text(),
            "Save Dir": self.save_dir_editor.text(),
            "Include File": self.include_file_editor.text(),
            "Layer Map": self.layer_map_editor.text(),
            "LVS Rule": self.lvs_rule_editor.text(),
            "Virtual Connect": self.virtual_connect_group.checkedButton().text(),
            "Virtual Name": self.virtual_name_editor.text(),
            "Text Depth": self.get_text_depth(),
            "LVS Options": self.get_lvs_options(),
            "PEX Path": self.pex_path_editor.text(),
            "Query File": self.query_editor.text(),
            "Cmd File": self.cmd_editor.text(),
            "Mapping File": self.mapping_editor.text(),
            "Pin File": self.pin_editor.text(),
            "Hcell File": self.hcell_file_editor.text(),
            "Corner List": self.get_corner_list(),
            "Temperature": self.temperature_editor.text(),
            "Extract Cmd": self.extract_cmd_editor.text(),
            "Power Extract": self.power_extract_group.checkedButton().text(),
            "Power Nets": self.power_nets_editor.text(),
            "Extract Mode": self.extract_mode_group.checkedButton().text(),
            "Couple Mode": self.couple_mode_group.checkedButton().text(),
            "Couple Abs Threshold": self.couple_abs_threshold_editor.text(),
            "Couple Rel Threshold": self.couple_rel_threshold_editor.text(),
            "Queue": self.queue_editor.text(),
            "Max Jobs": self.max_jobs_editor.text(),
            "Calibre Tool": self.calibre_tool_editor.text(),
            "Extract Tool": self.extract_tool_editor.text(),
        }

    def _apply_config_to_ui(self, config):
        editors = {
            "Project": self.project_name_editor,
            "Version": self.project_ver_editor,
            "Platform": self.platform_name_editor,
            "Sch Lib": self.sch_lib_name_editor,
            "Sch Cell": self.sch_cell_name_editor,
            "Sch View": self.sch_view_name_editor,
            "Lay Lib": self.lay_lib_name_editor,
            "Lay Cell": self.lay_cell_name_editor,
            "Lay View": self.lay_view_name_editor,
            "Cell List": self.cell_list_editor,
            "CDL Path": self.cdl_path_editor,
            "GDS Path": self.gds_path_editor,
            "Work Dir": self.work_dir_editor,
            "Save Dir": self.save_dir_editor,
            "Include File": self.include_file_editor,
            "Layer Map": self.layer_map_editor,
            "LVS Rule": self.lvs_rule_editor,
            "Virtual Name": self.virtual_name_editor,
            "PEX Path": self.pex_path_editor,
            "Query File": self.query_editor,
            "Cmd File": self.cmd_editor,
            "Mapping File": self.mapping_editor,
            "Pin File": self.pin_editor,
            "Hcell File": self.hcell_file_editor,
            "Temperature": self.temperature_editor,
            "Extract Cmd": self.extract_cmd_editor,
            "Power Nets": self.power_nets_editor,
            "Couple Abs Threshold": self.couple_abs_threshold_editor,
            "Couple Rel Threshold": self.couple_rel_threshold_editor,
            "Queue": self.queue_editor,
            "Max Jobs": self.max_jobs_editor,
            "Calibre Tool": self.calibre_tool_editor,
            "Extract Tool": self.extract_tool_editor,
        }
        for key, editor in editors.items():
            value = config.get(key)
            if value is not None:
                editor.setText(str(value))

        for key, group in (
            ("Virtual Connect", self.virtual_connect_group),
            ("Power Extract", self.power_extract_group),
            ("Extract Mode", self.extract_mode_group),
            ("Couple Mode", self.couple_mode_group),
        ):
            self._set_radio_value(group, config.get(key))

        self.set_text_depth(config.get("Text Depth"))
        lvs_options = config.get("LVS Options") or {}
        if lvs_options:
            self.build_lvs_option_ui(
                {
                    name: {"value": value, "choices": [value]}
                    for name, value in lvs_options.items()
                }
            )
        corner_list = set((config.get("Corner List") or "").split())
        for name, checkbox in self.corner_checkboxes.items():
            checkbox.setChecked(name in corner_list)

    def load_config_callback(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择配置文件", "", "JSON 文件 (*.json)"
        )
        if not file_path:
            return
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                config = json.load(f)
        except Exception as e:
            QMessageBox.warning(
                self, "Load Error", "Failed to load config: %s" % e
            )
            return
        self._loading_config = True
        try:
            self._apply_config_to_ui(config)
        finally:
            self._loading_config = False
        if config.get("LVS Rule"):
            self.lvs_path_changed_callback()
        for name, value in (config.get("LVS Options") or {}).items():
            info = self.lvs_option_buttons.get(name)
            if info is not None and value:
                self._set_radio_value(info["group"], value)
        self._sync_corners_from_config(config)
        print("[INFO] Config loaded from: %s" % file_path, flush=True)

    def _sync_corners_from_config(self, config):
        pex_path = (config.get("PEX Path") or "").strip()
        if not pex_path:
            return
        for subdir in ("CAPTAB", "TABLE"):
            path = os.path.join(pex_path, subdir)
            if os.path.isdir(path):
                self.refresh_corner_checkboxes(path)
                break
        corner_list = set((config.get("Corner List") or "").split())
        for name, checkbox in self.corner_checkboxes.items():
            checkbox.setChecked(name in corner_list)

    def _validate_config(self, config):
        try:
            max_jobs = int(config.get("Max Jobs") or 0)
        except ValueError:
            QMessageBox.warning(
                self, "Config Error", "Max Jobs must be an integer."
            )
            return None
        if max_jobs < 1:
            QMessageBox.warning(
                self, "Config Error", "Max Jobs must be >= 1."
            )
            return None
        config["Max Jobs"] = str(max_jobs)
        cell_list = (config.get("Cell List") or "").strip()
        has_cell_list = bool(cell_list) and os.path.isfile(cell_list)
        if not has_cell_list and (
            not config.get("Sch Lib") or not config.get("Sch Cell")
        ):
            QMessageBox.warning(
                self,
                "Config Error",
                "Please fill in Sch Lib and Sch Cell (or provide a Cell List).",
            )
            return None
        if not has_cell_list and (
            not config.get("Lay Lib") or not config.get("Lay Cell")
        ):
            QMessageBox.warning(
                self,
                "Config Error",
                "Please fill in Lay Lib and Lay Cell (or provide a Cell List).",
            )
            return None
        return config

    def save_config_callback(self):
        config = self._validate_config(self._collect_config())
        if config is None:
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self, "保存配置文件", "", "JSON 文件 (*.json)"
        )
        if not file_path:
            return
        try:
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=4, ensure_ascii=False)
            QMessageBox.information(
                self, "Success", "Configuration saved to:\n%s" % file_path
            )
        except Exception as e:
            QMessageBox.warning(
                self, "Save Error", "Failed to save config: %s" % e
            )

    @staticmethod
    def _dump_temp_config(config):
        config_path = os.path.join(
            tempfile.gettempdir(),
            "pex_config_%s.json"
            % datetime.now().strftime("%Y%m%d_%H%M%S_%f"),
        )
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        return config_path

    def run_callback(self):
        if self._pex_running:
            self.stop_pex()
            return

        config = self._validate_config(self._collect_config())
        if config is None:
            return
        if not config.get("Save Dir"):
            QMessageBox.warning(
                self, "Config Error", "Please fill in Save Dir."
            )
            return

        self._pex_running = True
        self._user_stopped = False
        self._run_pex_job = None
        self._set_run_state(True)
        self._current_result_dirs = []

        save_dir = config["Save Dir"]
        self._log_user_action(
            "[PEX] Project: %s, Save Dir: %s"
            % (config.get("Project", ""), save_dir)
        )
        print(
            "[INFO] Start PEX, save dir: %s" % save_dir, flush=True
        )

        try:
            self._run_pex_job = JwAlsRunPex(
                self._dump_temp_config(config)
            )
        except Exception as e:
            self._pex_running = False
            self._set_run_state(False)
            QMessageBox.warning(
                self,
                "Error",
                "Failed to initialize PEX: %s" % e,
            )
            return

        self.pex_log_file_ready.emit(self._run_pex_job.log_file)
        thread = threading.Thread(
            target=self._run_pex_thread,
            args=(self._run_pex_job,),
            daemon=True,
        )
        thread.start()

    def _run_pex_thread(self, job):
        error = ""
        try:
            job.batch_run()
        except Exception as e:
            error = str(e)
            print(traceback.format_exc(), flush=True)
        self.pex_result_dirs_ready.emit(list(getattr(job, "result_dirs", [])))
        self.pex_run_done.emit(not error, error)

    def stop_pex(self):
        self._user_stopped = True
        if self._run_pex_job is not None:
            self._run_pex_job.stop()

    def _on_pex_run_done(self, success, error):
        self._pex_running = False
        self.log_view_widget.stop()
        self.log_view_widget.flush()
        self._set_run_state(False)
        if self._user_stopped:
            QMessageBox.information(
                self, "PEX", "PEX run has been stopped."
            )
            return
        self.tab_widget.setCurrentWidget(self.log_widget)
        if success and not error:
            QMessageBox.information(
                self,
                "PEX",
                "PEX run finished. Check the Log tab for details.",
            )
        else:
            QMessageBox.warning(
                self,
                "PEX",
                "PEX run finished with error:\n%s" % error,
            )

    def _set_run_state(self, running):
        self.btn_run.setText("Stop" if running else "Run")
        self.btn_run.setObjectName("dangerBtn" if running else "primaryBtn")
        style = self.btn_run.style()
        if style is not None:
            style.unpolish(self.btn_run)
            style.polish(self.btn_run)
        self.btn_run.update()
        self.btn_load.setEnabled(not running)
        self.btn_save.setEnabled(not running)
        if running:
            self.log_view_widget.start()
        else:
            self.log_view_widget.stop()


JwAlsPexWidget = JwPexPage
RunPex = JwAlsRunPex
