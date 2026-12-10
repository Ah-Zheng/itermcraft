#!/usr/bin/env python3
"""iTerm2 狀態列元件：顯示目前 pane 裡 Claude Code 的 context window 用量。

資料來源（不需要改 Claude Code 設定）：
  1. pane 的前景程式 PID（iTerm2 變數 jobPid）
  2. ~/.claude/sessions/<pid>.json → sessionId、status
  3. ~/.claude/projects/*/<sessionId>.jsonl → 最後一則主對話回覆的 usage
     context 用量 = input_tokens + cache_creation_input_tokens + cache_read_input_tokens

注意：以上是 Claude Code 的內部檔案格式，不是公開 API，改版後可能要跟著調整。
用量在每則回覆寫入 transcript 後才更新；/compact 後要等下一則回覆才會反映。

安裝：Settings → Profiles → Session → Status bar enabled → Configure Status Bar，
把「Claude Context」元件拖進去。
"""

import glob
import json
import os
import re
import subprocess

CLAUDE_DIR = os.environ.get("ITERMCRAFT_CLAUDE_DIR", os.path.expanduser("~/.claude"))
# 設為 True 時，每次更新都把收到的 PID 與輸出印到 Scripts → Manage → Console
DEBUG = False

DEFAULT_WINDOW = 1_000_000
SMALL_WINDOW = 200_000
# 這些前綴的模型 context 上限是 200K；其餘（4.6 之後）為 1M
SMALL_WINDOW_PREFIXES = (
    "claude-3",
    "claude-haiku-4-5",
    "claude-sonnet-4-5",
    "claude-opus-4-5",
    "claude-opus-4-1",
    "claude-sonnet-4-2",  # claude-sonnet-4-2025xxxx
    "claude-opus-4-2",  # claude-opus-4-2025xxxx
)

WARN_PCT = 50
DANGER_PCT = 80
BAR_WIDTH = 10
TAIL_CHUNK = 256 * 1024
MAX_SCAN_BYTES = 16 * 1024 * 1024

# transcript 路徑 → (mtime_ns, size, 結果)，檔案沒變就不重讀
_usage_cache = {}


def load_session(pid):
    """讀 ~/.claude/sessions/<pid>.json；不是 Claude Code 的 PID 就回傳 None。"""
    if not pid:
        return None
    path = os.path.join(CLAUDE_DIR, "sessions", "{}.json".format(pid))
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if data.get("pid") != pid or not data.get("sessionId"):
        return None
    return data


def child_pids(pid):
    try:
        out = subprocess.run(
            ["/usr/bin/pgrep", "-P", str(pid)],
            capture_output=True, text=True, timeout=1,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(p) for p in out.split() if p.isdigit()]


def find_session(job_pid, shell_pid):
    """前景程式本身是 Claude Code，或是包了一層啟動器時找它的子程序。"""
    session = load_session(job_pid)
    if session or not job_pid or job_pid == shell_pid:
        return session
    for pid in child_pids(job_pid):
        session = load_session(pid)
        if session:
            return session
    return None


def find_transcript(session_id):
    matches = glob.glob(os.path.join(CLAUDE_DIR, "projects", "*", "{}.jsonl".format(session_id)))
    if not matches:
        return None
    return max(matches, key=os.path.getmtime)


def _usage_from_line(line):
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    if rec.get("type") != "assistant" or rec.get("isSidechain"):
        return None
    message = rec.get("message") or {}
    usage = message.get("usage")
    model = message.get("model") or ""
    # Claude Code 會寫入 model 為 "<synthetic>" 的假訊息（例如錯誤提示），usage 全為 0
    if not usage or model.startswith("<"):
        return None
    tokens = (
        usage.get("input_tokens", 0)
        + usage.get("cache_creation_input_tokens", 0)
        + usage.get("cache_read_input_tokens", 0)
    )
    return model, tokens


def last_usage(path):
    """從檔尾往前找最後一則主對話回覆，回傳 (model, tokens) 或 None。"""
    try:
        stat = os.stat(path)
    except OSError:
        return None
    cached = _usage_cache.get(path)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]

    result = None
    with open(path, "rb") as f:
        offset = stat.st_size
        pending = b""
        while offset > 0 and stat.st_size - offset < MAX_SCAN_BYTES:
            size = min(TAIL_CHUNK, offset)
            offset -= size
            f.seek(offset)
            lines = (f.read(size) + pending).split(b"\n")
            # 還沒讀到檔頭時，第一段可能是被切斷的半行，留到下一輪接起來
            pending = lines.pop(0) if offset > 0 else b""
            for line in reversed(lines):
                if line.strip():
                    result = _usage_from_line(line)
                    if result:
                        break
            if result:
                break

    _usage_cache[path] = (stat.st_mtime_ns, stat.st_size, result)
    return result


def context_window(model, override):
    if override:
        return override
    if model.startswith(SMALL_WINDOW_PREFIXES):
        return SMALL_WINDOW
    return DEFAULT_WINDOW


def short_model_name(model):
    """claude-opus-5-5 → Opus 5.5；claude-sonnet-4-20250514 → Sonnet 4"""
    parts = [p for p in model.replace("claude-", "", 1).split("-") if not re.fullmatch(r"\d{8}", p)]
    if not parts:
        return model
    return " ".join([parts[0].capitalize(), ".".join(parts[1:])]).strip()


def format_tokens(tokens):
    if tokens >= 1_000_000:
        return "{:.2f}M".format(tokens / 1_000_000)
    return "{}k".format(round(tokens / 1000))


def render(job_pid, shell_pid, window_override=0):
    session = find_session(job_pid, shell_pid)
    if not session:
        return ""
    busy = "⚙︎ " if session.get("status") == "busy" else ""

    transcript = find_transcript(session["sessionId"])
    usage = last_usage(transcript) if transcript else None
    if not usage:
        return "{}Claude —".format(busy)

    model, tokens = usage
    window = context_window(model, window_override)
    pct = min(100, round(tokens * 100 / window))
    level = "🔴" if pct >= DANGER_PCT else "🟡" if pct >= WARN_PCT else "🟢"
    filled = min(BAR_WIDTH, round(pct * BAR_WIDTH / 100))
    bar = "▓" * filled + "░" * (BAR_WIDTH - filled)
    return "{}{} {} {} {}% · {}".format(
        busy, level, short_model_name(model), bar, pct, format_tokens(tokens)
    )


def to_pid(value):
    """iTerm2 變數可能是 int、str 或 None，統一轉成 int。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_window(text):
    try:
        value = int(str(text).replace(",", "").replace("_", "").strip())
    except ValueError:
        return 0
    return value if value > 0 else 0


def main():
    import iterm2

    async def run(connection):
        component = iterm2.StatusBarComponent(
            short_description="Claude Context",
            detailed_description="顯示此 pane 中 Claude Code 的 context window 用量",
            knobs=[
                iterm2.StringKnob(
                    "Context 上限（留空依模型自動判斷）", "1000000", "", "window"
                ),
            ],
            exemplar="🟢 Opus 5.5 ▓▓▓░░░░░░░ 34% · 340k",
            update_cadence=2,
            identifier="com.itermcraft.claude-context",
        )

        @iterm2.StatusBarRPC
        async def claude_context(
            knobs,
            job_pid=iterm2.Reference("jobPid?"),
            shell_pid=iterm2.Reference("pid?"),
        ):
            try:
                text = render(
                    to_pid(job_pid), to_pid(shell_pid), parse_window(knobs.get("window", ""))
                )
            except Exception as error:  # 錯誤只會出現在 Console，狀態列顯示提示
                print("render 失敗 job_pid={!r} shell_pid={!r}: {!r}".format(job_pid, shell_pid, error))
                return "Claude ⚠︎"
            if DEBUG:
                print("job_pid={!r} shell_pid={!r} → {!r}".format(job_pid, shell_pid, text))
            return text

        await component.async_register(connection, claude_context)

    iterm2.run_forever(run)


if __name__ == "__main__":
    main()
