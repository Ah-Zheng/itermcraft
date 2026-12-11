"""取得 Claude 訂閱的 5 小時（session）與 7 天（week）用量（供 claude_panel.py 使用）。

資料來源：在背景定期執行 `claude -p /usage`，解析這兩行
  Current session: 59% used · resets Dec 11 at 1:50pm (Asia/Taipei)
  Current week (all models): 10% used · resets Dec 18 at 1am (Asia/Taipei)

- /usage 是 Claude Code 的本機指令，不會呼叫模型、不耗 token（2026-12-11 實測：
  連跑兩次，「Last 24h · N requests」計數不變）。成本只有每次啟動 claude 行程的幾秒。
- 不需要 hook 或 statusLine，組織設了 allowManagedHooksOnly 也能用。

注意：解析的是 /usage 給人看的文字格式，不是公開 API，改版後可能要跟著調整。
iTerm2 內建的 AI Usage 元件（claude_usage.sh）會丟掉 Current session 那行，所以另外做。
"""

import asyncio
import os
import re
import shutil
import time

# 背景重新整理間隔（秒）
REFRESH_SECONDS = int(os.environ.get("ITERMCRAFT_USAGE_REFRESH", "300"))
# 單次執行 claude -p /usage 的逾時（秒）
RUN_TIMEOUT = 90
# 超過這麼久沒有成功更新，就視為過期
STALE_SECONDS = REFRESH_SECONDS * 3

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


def report_body(text):
    """只留 /usage 報告本身：從第一行 Current … 開始，去掉前面的設定警告。"""
    lines = ANSI_RE.sub("", text).splitlines()
    for i, line in enumerate(lines):
        if line.startswith("Current "):
            return "\n".join(lines[i:]).strip()
    return text.strip()


def find_claude():
    path = os.environ.get("PATH", "")
    extra = os.pathsep.join(os.path.expanduser(p) for p in EXTRA_PATHS)
    return shutil.which("claude", path=path + os.pathsep + extra)


class UsageState:
    """最新一次的用量結果，所有呼叫端共用。"""

    def __init__(self):
        self.usage = {}
        self.report = ""
        self.error = ""
        self.updated_at = 0.0
        self.lock = asyncio.Lock()

    def snapshot(self):
        def item(key):
            if key not in self.usage:
                return None
            pct, reset = self.usage[key]
            return {"pct": pct, "reset": reset}

        return {
            "session": item("session"),
            "week": item("week"),
            "report": self.report,
            "error": self.error,
            "updated_at": self.updated_at,
            "stale": bool(self.updated_at) and time.time() - self.updated_at > STALE_SECONDS,
            "refreshing": self.lock.locked(),
            "refresh_seconds": REFRESH_SECONDS,
        }

    async def refresh(self):
        # 背景輪詢與手動更新同時觸發時，只跑一次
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
        if not usage:
            self.error = "解析不到用量（exit {}）：\n{}\n{}".format(
                proc.returncode, text.strip(), err.decode("utf-8", "replace").strip()
            )
            print(self.error)
            return

        self.usage = usage
        self.report = report_body(text)
        self.error = ""
        self.updated_at = time.time()

    async def poll_forever(self):
        while True:
            try:
                await self.refresh()
            except Exception as error:  # 背景迴圈不能因為單次失敗就停掉
                self.error = "更新失敗：{!r}".format(error)
                print(self.error)
            await asyncio.sleep(REFRESH_SECONDS)
