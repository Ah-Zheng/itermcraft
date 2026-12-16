"""Codex CLI 的 context 用量：讀該 pane 的 codex 正在寫的 rollout 檔（供 usage_panel.py 使用）。

做法：
  1. 用 `lsof -p <codex pid>` 找出該程序開著的 ~/.codex/sessions/**/rollout-*.jsonl
     （codex 整個執行期間都握著自己的 rollout 檔，所以 PID → 檔案是確定的，不必猜哪個 session）
  （百分比的算法見 used_percent，跟 /status 的「N% left」一致）
  2. 只讀檔尾，取最後一筆 event_msg/token_count 的
       info.last_token_usage.total_tokens  → 目前送進模型的 context 量
       info.model_context_window           → context 上限
     另外用 turn_context.model 取模型名稱、task_started／task_complete 判斷是否工作中。

rollout 內有帳號 ID 等資訊，這裡只回傳上面這幾個欄位，其餘一律不碰。
注意：rollout 格式不是公開 API，改版後可能要跟著調整（fixture：tests/fixtures/codex-rollout-0.178.0.jsonl）。
"""

import json
import os
import re
import subprocess

from claude_context import format_tokens

# 只讀檔尾這麼多 bytes；rollout 可能很大，最新的 token_count 一定在尾端
TAIL_BYTES = 512 * 1024
# Codex 算「剩餘 context」時先扣掉的固定開銷（system prompt 等），讓 % 跟 /status 一致
BASELINE_TOKENS = 12000
ROLLOUT_RE = re.compile(r"/rollout-[^/]*\.jsonl$")


def used_percent(tokens, window):
    """已用百分比，算法同 Codex /status 的「N% left」：(tokens - 基準) / (window - 基準)。"""
    effective = window - BASELINE_TOKENS
    if effective <= 0:
        return min(100, round(tokens * 100 / window))
    return min(100, max(0, round((tokens - BASELINE_TOKENS) * 100 / effective)))


def find_rollout(pid):
    """回傳 pid 開著的 rollout 檔路徑；找不到（或 lsof 失敗）回傳 None。"""
    try:
        out = subprocess.run(
            ["/usr/sbin/lsof", "-p", str(pid), "-Fn"],
            capture_output=True, text=True, timeout=2,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        if line.startswith("n") and ROLLOUT_RE.search(line):
            return line[1:]
    return None


def read_tail(path):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - TAIL_BYTES))
            data = f.read()
    except OSError:
        return ""
    text = data.decode("utf-8", "replace")
    # 從檔案中段開始讀時第一行可能被截斷，丟掉
    return text.split("\n", 1)[1] if size > TAIL_BYTES and "\n" in text else text


def parse_tail(text):
    """從 rollout 檔尾文字取出 (tokens, window, model, busy)；沒有的欄位是 None／False。"""
    tokens = window = model = None
    busy = False
    seen_state = False
    for line in reversed(text.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        payload = event.get("payload")
        if not isinstance(payload, dict):
            continue
        kind = payload.get("type")
        if event.get("type") == "turn_context" and model is None:
            model = payload.get("model")
        elif kind in ("task_started", "task_complete") and not seen_state:
            busy, seen_state = kind == "task_started", True
        elif kind == "token_count" and tokens is None:
            info = payload.get("info")
            if isinstance(info, dict):
                last = info.get("last_token_usage")
                if isinstance(last, dict) and isinstance(last.get("total_tokens"), (int, float)):
                    tokens = int(last["total_tokens"])
                    value = info.get("model_context_window")
                    window = int(value) if isinstance(value, (int, float)) and value > 0 else None
        if tokens is not None and model is not None and seen_state:
            break
    return tokens, window, model, busy


def context_info(codex_pid):
    """回傳跟 claude_context.context_info 同樣格式的 dict。

    找不到 rollout 檔、或還沒有 token_count（剛開啟、還沒回覆過）時，只回傳 {"busy": ...}，
    面板會顯示「還沒有用量資料」。
    """
    path = find_rollout(codex_pid)
    if not path:
        return {"busy": False}
    tokens, window, model, busy = parse_tail(read_tail(path))
    info = {"busy": busy}
    if tokens is None or not window:
        return info
    info.update(
        model_name=model or "codex",
        tokens=tokens,
        tokens_text=format_tokens(tokens),
        window=window,
        window_text=format_tokens(window),
        pct=used_percent(tokens, window),
    )
    return info
