"""agy（Antigravity CLI）的 context 用量：statusLine 寫快取，usage_panel.py 讀快取。

agy 不會留下以 PID 命名的 session 檔，但每次重畫自訂 statusLine 時，會把一包 JSON 從 stdin
傳給指令（scripts/agy/statusline.py）。該指令的父程序就是 agy 本身，所以用父程序 PID
當檔名存一份精簡快取，面板再用 pane 的 jobPid 找回來。

用到的欄位（2026-12-11 實測 agy 1.5.28）：
  context_window.total_input_tokens／context_window_size／used_percentage
  model.display_name、agent_state（idle 以外視為工作中）、conversation_id

payload 裡還有 email、quota 等，一律不寫進快取。
注意：payload 格式不是正式公開的 API，改版後可能要跟著調整。
"""

import json
import os
import time

from claude_context import format_tokens

CACHE_DIR = os.environ.get(
    "ITERMCRAFT_AGY_CACHE", os.path.expanduser("~/Library/Caches/itermcraft/agy-statusline")
)


def _path(pid):
    return os.path.join(CACHE_DIR, "{}.json".format(pid))


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def summarize(payload, pid):
    """從 statusLine payload 只挑出面板需要的欄位。"""
    window = payload.get("context_window") or {}
    model = payload.get("model") or {}
    return {
        "pid": pid,
        "conversation_id": payload.get("conversation_id") or "",
        "model_name": model.get("display_name") or model.get("id") or "",
        "agent_state": payload.get("agent_state") or "",
        "tokens": window.get("total_input_tokens"),
        "window": window.get("context_window_size"),
        "pct": window.get("used_percentage"),
        "updated_at": time.time(),
    }


def write_cache(summary):
    """原子寫入 <pid>.json，順便清掉已經結束的 agy 留下的檔案。"""
    os.makedirs(CACHE_DIR, mode=0o700, exist_ok=True)
    path = _path(summary["pid"])
    tmp = "{}.{}.tmp".format(path, os.getpid())
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False)
    os.replace(tmp, path)

    for name in os.listdir(CACHE_DIR):
        stem = name[:-len(".json")] if name.endswith(".json") else ""
        if stem.isdigit() and int(stem) != summary["pid"] and not _alive(int(stem)):
            try:
                os.remove(os.path.join(CACHE_DIR, name))
            except OSError:
                pass


def read_cache(pid):
    try:
        with open(_path(pid), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if data.get("pid") == pid else None


def context_info(agy_pid):
    """回傳跟 claude_context.context_info 同樣格式的 dict。

    還沒有快取（沒設 statusLine，或 agy 還沒重畫過狀態列）時回傳 {"busy": False, "missing": True}。
    """
    data = read_cache(agy_pid)
    if not data:
        return {"busy": False, "missing": True}
    info = {"busy": data.get("agent_state") not in ("", "idle")}
    tokens, window, pct = data.get("tokens"), data.get("window"), data.get("pct")
    if tokens is None or not window:
        return info
    if pct is None:
        pct = tokens * 100 / window
    info.update(
        model_name=data.get("model_name") or "agy",
        tokens=tokens,
        tokens_text=format_tokens(tokens),
        window=window,
        window_text=format_tokens(window),
        pct=min(100, round(pct)),
    )
    return info
