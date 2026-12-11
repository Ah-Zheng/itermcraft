"""取得 Antigravity CLI（agy）的額度用量，並找出某個 pane 裡 agy 的 PID（供 usage_panel.py 使用）。

資料來源：在背景定期執行 `agy -p /usage --output-format json`，讀其中的
  command.data.groups[].buckets[]  → window（5h／weekly）、remaining_fraction、reset_time

- /usage 不會呼叫模型、不耗 token（2026-12-11 實測：num_turns 0、total_tokens 0、
  沒有建立 conversation）。
- agy 回報的是「剩餘」比例，面板統一顯示「已用」，所以換算成 1 - remaining_fraction。
- 還沒用過的分組可能沒有 reset_time。

注意：JSON 結構不是正式公開的 API，改版後可能要跟著調整。
"""

import json
import os
import re
import subprocess
from datetime import datetime

from usage_poll import PolledUsage, UsageError

WINDOW_LABELS = {"5h": "5 小時", "weekly": "7 天"}
WINDOW_ORDER = ("5h", "weekly")
# 分組說明的格式：Models within this group: Gemini 4 Neon, Gemini 4 Carbon, Orchestrator (Neon)
GROUP_MODELS_RE = re.compile(r"Models within this group:\s*(.+)$")
# statusLine 的模型名稱帶著思考強度：Gemini 4 Neon (Medium)
EFFORT_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*$")


def format_reset(iso):
    """2026-12-13T02:10:33Z → 本地時間 Dec 13 at 10:10am（跟 Claude /usage 的寫法一致）。"""
    if not iso:
        return ""
    try:
        when = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return iso
    hour = when.hour % 12 or 12
    return "{:%b} {} at {}:{:02d}{}".format(when, when.day, hour, when.minute, "am" if when.hour < 12 else "pm")


def load_json(text):
    """stdout 正常只有一行 JSON；保險起見，前面若混了其他文字就從最後一個 JSON 行讀。"""
    try:
        return json.loads(text)
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    raise UsageError("agy 的輸出不是 JSON：\n{}".format(text.strip()))


def parse_groups(data):
    try:
        raw_groups = data["command"]["data"]["groups"]
    except (KeyError, TypeError):
        raise UsageError("agy 的輸出缺少 command.data.groups：\n{}".format(json.dumps(data, ensure_ascii=False)))

    groups = []
    for group in raw_groups:
        buckets = {b.get("window"): b for b in group.get("buckets", []) if "remaining_fraction" in b}
        meters = [
            {
                "label": WINDOW_LABELS[window],
                "pct": round((1 - float(buckets[window]["remaining_fraction"])) * 100),
                "reset": format_reset(buckets[window].get("reset_time", "")),
            }
            for window in WINDOW_ORDER if window in buckets
        ]
        if meters:
            groups.append({"name": group.get("name"), "models": group_models(group), "meters": meters})
    if not groups:
        raise UsageError("agy 的輸出裡沒有任何額度資料")
    return groups


def group_models(group):
    match = GROUP_MODELS_RE.search(group.get("description") or "")
    return [m.strip() for m in match.group(1).split(",") if m.strip()] if match else []


def mark_active_group(groups, model_name):
    """全部分組都保留，目前模型所屬的分組排最前面並標上 active；比對不到（或還不知道模型）就照原順序。"""
    if not model_name:
        return groups
    names = {model_name, EFFORT_SUFFIX_RE.sub("", model_name)}
    marked = [dict(g, active=bool(names & set(g.get("models", [])))) for g in groups]
    return sorted(marked, key=lambda g: not g["active"])


class AgyUsageState(PolledUsage):
    NAME = "agy"
    EXECUTABLE = "agy"
    EXTRA_PATHS = ("~/.antigravity/antigravity/bin",)
    ARGS = ("-p", "/usage", "--output-format", "json")

    def parse(self, text):
        data = load_json(text)
        groups = parse_groups(data)
        report = data.get("response") or ""
        return groups, report.strip()


def _process_args(pids):
    """依 pids 的順序回傳各自的指令列；已結束的程序回傳空字串。"""
    try:
        out = subprocess.run(
            ["/bin/ps", "-o", "pid=,args=", "-p", ",".join(str(p) for p in pids)],
            capture_output=True, text=True, timeout=1,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ["" for _ in pids]
    found = {}
    for line in out.splitlines():
        pid, _, args = line.strip().partition(" ")
        if pid.isdigit():
            found[int(pid)] = args.strip()
    return [found.get(pid, "") for pid in pids]


def find_agy_pid(job_pid, shell_pid, job_name, child_pids):
    """回傳 pane 裡 agy 的 PID：前景程式本身是 agy，或是包了一層啟動器時它的子程序是 agy。

    不是 agy 就回傳 None。child_pids：回傳某 PID 子程序清單的函式（沿用 claude_context.child_pids）。
    """
    if not job_pid:
        return None
    if os.path.basename(job_name or "") == "agy":
        return job_pid
    if job_pid == shell_pid:
        return None
    pids = [job_pid] + child_pids(job_pid)
    for pid, args in zip(pids, _process_args(pids)):
        parts = args.split()
        if parts and os.path.basename(parts[0]) == "agy":
            return pid
    return None
