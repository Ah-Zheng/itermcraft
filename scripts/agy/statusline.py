#!/usr/bin/env python3
"""agy 的自訂 statusLine 指令：把 context 用量寫給 Toolbelt 的 Usage 面板，並輸出一行狀態列。

設定方式（在 agy 裡執行一次）：
  /statusline <本檔的絕對路徑>
建議再到 ~/.gemini/antigravity-cli/settings.json 的 statusLine 加上 "stack_with_default": true，
讓 agy 內建的狀態列與本檔的輸出上下並列，不會被取代。

agy 直接執行本檔，所以父程序（os.getppid()）就是 agy 本身；快取檔以它命名。
寫快取失敗也不能讓狀態列壞掉，所以只印出錯誤摘要。
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "lib"))

import agy_context  # noqa: E402
from claude_context import format_tokens  # noqa: E402


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        print("statusline: 讀不到 agy 的 JSON")
        return

    summary = agy_context.summarize(payload, os.getppid())
    try:
        agy_context.write_cache(summary)
        note = ""
    except OSError as error:
        note = " · 快取寫入失敗：{}".format(error.strerror or error)

    parts = [summary["model_name"]] if summary["model_name"] else []
    if summary["tokens"] is not None and summary["window"]:
        parts.append("ctx {}/{} ({}%)".format(
            format_tokens(summary["tokens"]), format_tokens(summary["window"]), round(summary["pct"] or 0)))
    print(" · ".join(parts) + note)


if __name__ == "__main__":
    main()
