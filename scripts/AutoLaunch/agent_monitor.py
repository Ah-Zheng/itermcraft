#!/usr/bin/env python3
"""監看所有 session 裡的 Claude Code，依狀態改分頁顏色並寫入 user.claudeState。

狀態：
  working  Claude 正在跑               → 藍
  waiting  卡在權限確認或選項，等你回應 → 黃
  done     跑完了、但你還沒切過去看     → 綠（切到該 pane 後消失）
  idle     Claude 在待命               → 還原原本的分頁顏色
  （空字串） 這個 pane 沒有 Claude Code

判斷來源（不需要 Claude Code hooks）：
  1. ~/.claude/sessions/<pid>.json 的 status（"busy" 視為 working）
  2. 畫面最後幾行比對 WAITING_PATTERNS／WORKING_PATTERNS
畫面比對依賴 Claude Code 的介面文字，改版後可能要調整下方的 pattern。

另外可在 Profile 的 Badge 填 \\(user.claudeState) 直接顯示狀態文字。
"""

import os
import re
import sys
import time

# 與 claude_context.py 共用 Claude Code session 查找邏輯
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from claude_context import find_session, to_pid  # noqa: E402

POLL_SECONDS = 1.0
# 前景程式不是 Claude 時，隔多久才再查一次子程序（pgrep 有成本）
NEGATIVE_CACHE_SECONDS = 10
# 只看畫面最後幾行非空白內容，避免捲動區的舊文字誤判
TAIL_LINES = 15
DEBUG = False

STATE_VARIABLE = "user.claudeState"

COLORS = {
    "working": (64, 128, 255),
    "waiting": (255, 196, 0),
    "done": (0, 200, 120),
}

WAITING_PATTERNS = [re.compile(p) for p in (
    r"Do you want to (proceed|make this edit|create|allow|run)",
    r"Enter to select",
    r"Esc to cancel",
)]
WORKING_PATTERNS = [re.compile(p, re.IGNORECASE) for p in (
    r"esc to interrupt",
)]


def tail_lines(lines, count=TAIL_LINES):
    return [line for line in lines if line.strip()][-count:]


def classify(claude_status, lines, prev_state, focused):
    """回傳新狀態。claude_status 為 None 表示這個 pane 沒有 Claude Code。"""
    if claude_status is None:
        return ""
    tail = tail_lines(lines)
    if any(p.search(line) for p in WAITING_PATTERNS for line in tail):
        return "waiting"
    if claude_status == "busy" or any(p.search(line) for p in WORKING_PATTERNS for line in tail):
        return "working"
    if prev_state in ("working", "waiting", "done") and not focused:
        return "done"
    return "idle"


class SessionWatch:
    """單一 session 的狀態與原本的分頁顏色。"""

    def __init__(self):
        self.state = ""
        self.original = None  # (use_tab_color, tab_color)，第一次改色前記下
        self.miss = None  # (job_pid, 時間)：前景程式不是 Claude 的快取


def lookup_status(watch, job_pid, shell_pid):
    """回傳 Claude Code 的 status 字串（沒有 status 時為 ""），不是 Claude 時回傳 None。"""
    now = time.monotonic()
    if watch.miss and watch.miss[0] == job_pid and now - watch.miss[1] < NEGATIVE_CACHE_SECONDS:
        return None
    session = find_session(job_pid, shell_pid)
    if not session:
        watch.miss = (job_pid, now)
        return None
    watch.miss = None
    return session.get("status") or ""


def main():
    import asyncio

    import iterm2

    async def apply_state(session, watch, state):
        if state in COLORS:
            if watch.original is None:
                profile = await session.async_get_profile()
                watch.original = (profile.use_tab_color, profile.tab_color)
            change = iterm2.LocalWriteOnlyProfile()
            change.set_tab_color(iterm2.Color(*COLORS[state]))
            change.set_use_tab_color(True)
            await session.async_set_profile_properties(change)
        elif watch.original is not None:
            use_color, color = watch.original
            change = iterm2.LocalWriteOnlyProfile()
            if color is not None:
                change.set_tab_color(color)
            change.set_use_tab_color(bool(use_color))
            await session.async_set_profile_properties(change)
            watch.original = None
        await session.async_set_variable(STATE_VARIABLE, state)

    def all_sessions(app):
        windows = getattr(app, "windows", None) or app.terminal_windows
        for window in windows:
            for tab in window.tabs:
                yield from tab.sessions

    def focused_session_id(app):
        if app.app_active is False:
            return None
        window = getattr(app, "current_window", None) or app.current_terminal_window
        if not window or not window.current_tab or not window.current_tab.current_session:
            return None
        return window.current_tab.current_session.session_id

    async def check(session, watch, focused_id):
        job_pid = to_pid(await session.async_get_variable("jobPid"))
        shell_pid = to_pid(await session.async_get_variable("pid"))
        status = lookup_status(watch, job_pid, shell_pid)
        lines = []
        if status is not None:
            contents = await session.async_get_screen_contents()
            lines = [contents.line(i).string for i in range(contents.number_of_lines)]
        state = classify(status, lines, watch.state, session.session_id == focused_id)
        if state != watch.state:
            if DEBUG:
                print("{} {!r} → {!r}".format(session.session_id, watch.state, state))
            await apply_state(session, watch, state)
            watch.state = state

    async def run(connection):
        app = await iterm2.async_get_app(connection)
        watches = {}
        while True:
            focused_id = focused_session_id(app)
            alive = set()
            for session in list(all_sessions(app)):
                alive.add(session.session_id)
                watch = watches.setdefault(session.session_id, SessionWatch())
                try:
                    await check(session, watch, focused_id)
                except Exception as error:  # session 剛關閉等情況，只記錄不中斷監看
                    print("監看失敗 {}: {!r}".format(session.session_id, error))
            for session_id in set(watches) - alive:
                del watches[session_id]
            await asyncio.sleep(POLL_SECONDS)

    iterm2.run_forever(run)


if __name__ == "__main__":
    main()
