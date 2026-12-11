"""取得 Claude 訂閱的 5 小時（session）與 7 天（week）用量（供 usage_panel.py 使用）。

資料來源：在背景定期執行 `claude -p /usage`，解析這兩行
  Current session: 1% used · 13m of 5h · resets Dec 12 at 4:40am (Asia/Taipei)
  Current week (all models): 3% used · day 3 of 7 · resets Dec 16 at 12am (Asia/Taipei)
（`used` 與 `resets` 之間的段落會隨版本增減，所以只抓種類、百分比、resets 三個錨點，不寫死順序。
每一版的真實輸出存在 tests/fixtures/，格式再變時把新輸出加進去跑 tests/test_usage_parsers.py。）

- /usage 是 Claude Code 的本機指令，不會呼叫模型、不耗 token（2026-12-11 實測：
  連跑兩次，「Last 24h · N requests」計數不變）。成本只有每次啟動 claude 行程的幾秒。
- 不需要 hook 或 statusLine，組織設了 allowManagedHooksOnly 也能用。

注意：解析的是 /usage 給人看的文字格式，不是公開 API，改版後可能要跟著調整。
iTerm2 內建的 AI Usage 元件（claude_usage.sh）會丟掉 Current session 那行，所以另外做。
"""

import re

from usage_poll import PolledUsage, UsageError

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# 只抓不太會變的部分：行首的種類、「N% used」、「resets …」，三者之間夾什麼、順序如何都不管
KIND_RE = re.compile(r"^\W*Current (?P<kind>session|week \(all models\))(?!\w)")
PCT_RE = re.compile(r"(?P<pct>\d+(?:\.\d+)?)\s*%\s*used")
RESET_RE = re.compile(r"\bresets\s+(?P<reset>[^·]+)")
TZ_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*$")
LABELS = (("session", "5 小時"), ("week", "7 天（所有模型）"))


def parse_usage(text):
    """從 /usage 輸出取出 {'session': (pct, reset), 'week': (pct, reset)}，缺的鍵就不放。"""
    result = {}
    for raw in ANSI_RE.sub("", text).splitlines():
        line = raw.strip()
        kind = KIND_RE.match(line)
        pct = PCT_RE.search(line)
        if not kind or not pct:
            continue
        key = "session" if kind.group("kind") == "session" else "week"
        found = RESET_RE.search(line)
        reset = TZ_SUFFIX_RE.sub("", found.group("reset").strip()) if found else ""
        result[key] = (round(float(pct.group("pct"))), reset)
    return result


def report_body(text):
    """只留 /usage 報告本身：從第一行 Current … 開始，去掉前面的設定警告。"""
    lines = ANSI_RE.sub("", text).splitlines()
    for i, line in enumerate(lines):
        if KIND_RE.match(line.strip()):
            return "\n".join(lines[i:]).strip()
    return text.strip()


class UsageState(PolledUsage):
    NAME = "claude"
    EXECUTABLE = "claude"
    EXTRA_PATHS = ("~/.claude/local",)
    ARGS = ("-p", "/usage")

    def env(self):
        env = super().env()
        # 跟 iTerm2 內建的 claude_usage.sh 一樣：拿掉 API key，才會查訂閱用量
        env.pop("ANTHROPIC_API_KEY", None)
        return env

    def parse(self, text):
        usage = parse_usage(text)
        if not usage:
            raise UsageError("解析不到用量：\n{}".format(text.strip()))
        meters = [
            {"label": label, "pct": usage[key][0], "reset": usage[key][1]}
            for key, label in LABELS if key in usage
        ]
        return [{"name": None, "meters": meters}], report_body(text)
