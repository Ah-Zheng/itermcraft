"""找出某個 pane 裡指定 CLI 的 PID（agy、codex 共用）。"""

import os
import subprocess


def process_args(pids):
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


def find_cli_pid(name, job_pid, shell_pid, job_name, child_pids):
    """回傳 pane 裡 name 這個 CLI 的 PID：前景程式本身就是它，或是包了一層啟動器時它的子程序是它。

    不是就回傳 None。child_pids：回傳某 PID 子程序清單的函式（沿用 claude_context.child_pids）。
    """
    if not job_pid:
        return None
    if os.path.basename(job_name or "") == name:
        return job_pid
    if job_pid == shell_pid:
        return None
    pids = [job_pid] + child_pids(job_pid)
    for pid, args in zip(pids, process_args(pids)):
        parts = args.split()
        if parts and os.path.basename(parts[0]) == name:
            return pid
    return None
