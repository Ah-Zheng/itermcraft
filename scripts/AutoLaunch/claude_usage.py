#!/usr/bin/env python3
"""iTerm2 狀態列元件：顯示 Claude 訂閱的 5 小時（session）與 7 天（week）用量。

資料來源：在背景定期執行 `claude -p /usage`，解析這兩行
  Current session: 59% used · resets Dec 11 at 1:50pm (Asia/Taipei)
  Current week (all models): 10% used · resets Dec 18 at 1am (Asia/Taipei)

- /usage 是 Claude Code 的本機指令，不會呼叫模型、不耗 token（2026-12-11 實測：
  連跑兩次，「Last 24h · N requests」計數不變）。成本只有每次啟動 claude 行程的幾秒。
- 不需要 hook 或 statusLine，組織設了 allowManagedHooksOnly 也能用。
- 所有 pane 共用同一份結果，不會每個 pane 各跑一次。
- 點元件會立即重新整理，並跳出完整的 /usage 報告。

注意：解析的是 /usage 給人看的文字格式，不是公開 API，改版後可能要跟著調整。
iTerm2 內建的 AI Usage 元件（claude_usage.sh）會丟掉 Current session 那行，所以另外做這個。

安裝：Settings → Profiles → Session → Status bar enabled → Configure Status Bar，
把「Claude Usage」元件拖進去。
"""

import asyncio
import html
import os
import re
import shutil
import time

# 背景重新整理間隔（秒）
REFRESH_SECONDS = int(os.environ.get("ITERMCRAFT_USAGE_REFRESH", "300"))
# 單次執行 claude -p /usage 的逾時（秒）
RUN_TIMEOUT = 90
# 超過這麼久沒有成功更新，就在數字後面標示 (舊)
STALE_SECONDS = REFRESH_SECONDS * 3
# 設為 True 時，每次更新都把輸出印到 Scripts → Manage → Console
DEBUG = False

WARN_PCT = 50
DANGER_PCT = 80

# AutoLaunch 腳本的 PATH 通常不含使用者自己的 bin，補上 claude 常見的安裝位置
EXTRA_PATHS = (
    "~/.local/bin",
    "~/.claude/local",
    "/opt/homebrew/bin",
    "/usr/local/bin",
)

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
LINE_RE = re.compile(
    r"^Current (?P<kind>session|week \(all models\)):\s*"
    r"(?P<pct>\d+(?:\.\d+)?)%\s*used"
    r"(?:\s*·\s*resets\s+(?P<reset>.+?))?\s*$"
)
TZ_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*$")


def parse_usage(text):
    """從 /usage 輸出取出 {'session': (pct, reset), 'week': (pct, reset)}，缺的鍵就不放。"""
    result = {}
    for raw in ANSI_RE.sub("", text).splitlines():
        match = LINE_RE.match(raw.strip())
        if not match:
            continue
        key = "session" if match.group("kind") == "session" else "week"
        reset = TZ_SUFFIX_RE.sub("", match.group("reset") or "")
        result[key] = (round(float(match.group("pct"))), reset)
    return result


def short_reset(reset):
    """'Dec 11 at 1:50pm' → '1:50pm'；'Dec 18 at 1am' → 'Dec 18'"""
    _, sep, clock = reset.partition(" at ")
    return clock if sep else reset


def level(pct):
    return "🔴" if pct >= DANGER_PCT else "🟡" if pct >= WARN_PCT else "🟢"


def render(usage, stale=False):
    if not usage:
        return ""
    parts = []
    if "session" in usage:
        pct, reset = usage["session"]
        when = " ↻{}".format(short_reset(reset)) if reset else ""
        parts.append("5h {}{}%{}".format(level(pct), pct, when))
    if "week" in usage:
        pct, _ = usage["week"]
        parts.append("7d {}{}%".format(level(pct), pct))
    return " · ".join(parts) + (" (舊)" if stale else "")


def find_claude():
    path = os.environ.get("PATH", "")
    extra = os.pathsep.join(os.path.expanduser(p) for p in EXTRA_PATHS)
    return shutil.which("claude", path=path + os.pathsep + extra)


class UsageState:
    """所有 pane 共用的最新結果。"""

    def __init__(self):
        self.usage = {}
        self.report = ""
        self.error = ""
        self.updated_at = 0.0
        self.lock = asyncio.Lock()

    def text(self):
        if self.usage:
            stale = time.time() - self.updated_at > STALE_SECONDS
            return render(self.usage, stale)
        if self.error:
            return "Claude 用量 ⚠︎"
        return "Claude 用量 …"

    async def refresh(self):
        # 背景輪詢與點擊同時觸發時，只跑一次
        if self.lock.locked():
            async with self.lock:
                return
        async with self.lock:
            await self._refresh()

    async def _refresh(self):
        claude = find_claude()
        if not claude:
            self.error = "找不到 claude 執行檔（已找過 PATH 與 {}）".format(", ".join(EXTRA_PATHS))
            print(self.error)
            return

        env = dict(os.environ)
        # 跟 iTerm2 內建的 claude_usage.sh 一樣：拿掉 API key，才會查訂閱用量
        env.pop("ANTHROPIC_API_KEY", None)
        try:
            proc = await asyncio.create_subprocess_exec(
                claude, "-p", "/usage",
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=os.path.expanduser("~"),
                env=env,
            )
            try:
                out, err = await asyncio.wait_for(proc.communicate(), RUN_TIMEOUT)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                self.error = "claude -p /usage 超過 {} 秒沒有回應".format(RUN_TIMEOUT)
                print(self.error)
                return
        except OSError as error:
            self.error = "無法執行 claude：{!r}".format(error)
            print(self.error)
            return

        text = out.decode("utf-8", "replace")
        usage = parse_usage(text)
        if DEBUG:
            print("exit={} usage={!r}\n{}".format(proc.returncode, usage, text))
        if not usage:
            self.error = "解析不到用量（exit {}）：\n{}\n{}".format(
                proc.returncode, text.strip(), err.decode("utf-8", "replace").strip()
            )
            print(self.error)
            return

        self.usage = usage
        self.report = text.strip()
        self.error = ""
        self.updated_at = time.time()

    def popover_html(self):
        if self.report:
            body = html.escape(self.report)
            updated = time.strftime("%H:%M:%S", time.localtime(self.updated_at))
            footer = "更新於 {}（每 {} 秒自動更新，點元件立即更新）".format(updated, REFRESH_SECONDS)
        else:
            body = html.escape(self.error or "尚未取得資料，請稍候。")
            footer = ""
        return (
            "<html><body style='font: 12px Menlo, monospace; margin: 8px;'>"
            "<pre style='white-space: pre-wrap; margin: 0;'>{}</pre>"
            "<p style='color: gray;'>{}</p></body></html>"
        ).format(body, html.escape(footer))


def main():
    import iterm2

    state = UsageState()

    async def poll_forever():
        while True:
            try:
                await state.refresh()
            except Exception as error:  # 背景迴圈不能因為單次失敗就停掉
                state.error = "更新失敗：{!r}".format(error)
                print(state.error)
            await asyncio.sleep(REFRESH_SECONDS)

    async def run(connection):
        component = iterm2.StatusBarComponent(
            short_description="Claude Usage",
            detailed_description="顯示 Claude 訂閱的 5 小時與 7 天用量（來自 claude -p /usage）",
            knobs=[],
            exemplar="5h 🟡59% ↻1:50pm · 7d 🟢10%",
            update_cadence=10,
            identifier="com.itermcraft.claude-usage",
        )

        @iterm2.StatusBarRPC
        async def claude_usage(knobs):
            return state.text()

        @iterm2.RPC
        async def on_click(session_id):
            await state.refresh()
            await component.async_open_popover(
                session_id, state.popover_html(), iterm2.util.Size(560, 420)
            )

        await component.async_register(connection, claude_usage, onclick=on_click)
        asyncio.get_running_loop().create_task(poll_forever())

    iterm2.run_forever(run)


if __name__ == "__main__":
    main()
