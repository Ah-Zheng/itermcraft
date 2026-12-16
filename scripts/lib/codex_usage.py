"""取得 Codex CLI 的 ChatGPT 訂閱額度：5 小時（primary）與 7 天（secondary）（供 usage_panel.py 使用）。

資料來源：在背景啟動 `codex app-server`（stdio JSON-RPC），送出
  initialize → initialized → account/rateLimits/read
讀回 rateLimitsByLimitId 裡每組額度的 primary／secondary：
  usedPercent、windowDurationMins、resetsAt（epoch 秒）

- account/rateLimits/read 只查帳號額度，不開 thread、不呼叫模型、不耗 token。
- 回傳的是「已用」百分比，不必像 agy 再換算。
- 回應裡有 accountId 等帳號資訊，一律不放進面板（report 只留額度本身）。
- 只支援 ChatGPT 登入；用 API key 登入的 Codex 沒有這種額度，會顯示錯誤訊息。

注意：app-server 標示為 experimental，協定不是穩定 API，改版後可能要跟著調整。
協定 schema 可用 `codex app-server generate-json-schema --out <資料夾>` 重新產生來比對。
"""

import asyncio
import json
import os
from datetime import datetime, timezone

from agy_usage import format_reset
from usage_poll import RUN_TIMEOUT, PolledUsage, UsageError

MAIN_LIMIT_ID = "codex"
WINDOWS = (("primary", "5 小時"), ("secondary", "7 天"))


def window_label(minutes, fallback):
    """300 → 5 小時、10080 → 7 天；沒有時長或不是正數時用 fallback。"""
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or minutes <= 0:
        return fallback
    minutes = int(minutes)
    if minutes % 1440 == 0:
        return "{} 天".format(minutes // 1440)
    if minutes % 60 == 0:
        return "{} 小時".format(minutes // 60)
    return "{} 分鐘".format(minutes)


def format_epoch(seconds):
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return ""
    return format_reset(datetime.fromtimestamp(seconds, timezone.utc).isoformat())


def parse_limits(result):
    """從 account/rateLimits/read 的 result 取出面板用的 (groups, report)。"""
    if not isinstance(result, dict):
        raise UsageError("codex 的回應不是物件：{!r}".format(result))
    by_id = result.get("rateLimitsByLimitId")
    if not isinstance(by_id, dict) or not by_id:
        single = result.get("rateLimits")
        by_id = {MAIN_LIMIT_ID: single} if isinstance(single, dict) else {}

    groups, details = [], []
    for limit_id, snap in by_id.items():
        if not isinstance(snap, dict):
            continue
        meters = []
        for key, fallback in WINDOWS:
            window = snap.get(key)
            if not isinstance(window, dict) or window.get("usedPercent") is None:
                continue
            meters.append({
                "label": window_label(window.get("windowDurationMins"), fallback),
                "pct": round(float(window["usedPercent"])),
                "reset": format_epoch(window.get("resetsAt")),
            })
        if meters:
            groups.append({"name": snap.get("limitName") or limit_id, "meters": meters})
            details.append((limit_id, snap))
    if not groups:
        shown = {k: v for k, v in result.items() if k != "accountId"}
        raise UsageError("codex 的回應裡沒有任何額度資料（API key 登入沒有訂閱額度）：\n{}".format(
            json.dumps(shown, ensure_ascii=False)))

    # 主要的 codex 額度排最前面（sort 穩定，其餘維持原順序）
    order = sorted(range(len(groups)), key=lambda i: details[i][0] != MAIN_LIMIT_ID)
    groups = [groups[i] for i in order]
    details = [details[i] for i in order]
    report = report_text(groups, [snap for _, snap in details])
    if len(groups) == 1:  # 只有一組就不顯示分組標題，跟 Claude 一致
        groups[0]["name"] = None
    return groups, report


def report_text(groups, snaps):
    lines = []
    for group, snap in zip(groups, snaps):
        lines.append("{}（方案：{}）".format(group["name"], snap.get("planType") or "未知"))
        for m in group["meters"]:
            reset = " · 重置 " + m["reset"] if m["reset"] else ""
            lines.append("  {}：已用 {}%{}".format(m["label"], m["pct"], reset))
        if snap.get("rateLimitReachedType"):
            lines.append("  已達上限：{}".format(snap["rateLimitReachedType"]))
        credits = snap.get("credits") or {}
        if credits.get("unlimited"):
            lines.append("  Credits：無限制")
        elif credits.get("hasCredits"):
            lines.append("  Credits 餘額：{}".format(credits.get("balance")))
    return "\n".join(lines)


class CodexUsageState(PolledUsage):
    NAME = "codex"
    EXECUTABLE = "codex"
    EXTRA_PATHS = ("~/.codex/packages/standalone/current/bin",)
    ARGS = ("app-server",)

    def parse(self, text):
        try:
            result = json.loads(text)
        except ValueError:
            raise UsageError("codex 的輸出不是 JSON：\n{}".format(text.strip()))
        return parse_limits(result)

    async def _run(self):
        """跟 app-server 走完 JSON-RPC 握手，回傳 account/rateLimits/read 的 result（JSON 文字）。"""
        executable = self.find_executable()
        if not executable:
            raise UsageError("找不到 codex 執行檔（已找過 PATH 與 {}）".format(", ".join(self.search_paths())))
        try:
            proc = await asyncio.create_subprocess_exec(
                executable, *self.ARGS,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                cwd=os.path.expanduser("~"),
                env=self.env(),
            )
        except OSError as error:
            raise UsageError("無法執行 codex：{!r}".format(error))
        try:
            return await asyncio.wait_for(self._rpc(proc), RUN_TIMEOUT)
        except asyncio.TimeoutError:
            raise UsageError("codex app-server 超過 {} 秒沒有回應".format(RUN_TIMEOUT))
        finally:
            if proc.returncode is None:
                proc.kill()
            await proc.wait()

    @staticmethod
    async def _rpc(proc):
        async def send(message):
            proc.stdin.write((json.dumps(message) + "\n").encode())
            await proc.stdin.drain()

        async def reply_to(request_id):
            while True:
                line = await proc.stdout.readline()
                if not line:
                    raise UsageError("codex app-server 提前結束")
                try:
                    message = json.loads(line)
                except ValueError:
                    continue  # 非 JSON 的雜訊行
                if not isinstance(message, dict) or message.get("id") != request_id:
                    continue  # 通知或別的請求
                if "error" in message:
                    raise UsageError("codex app-server 回報錯誤：{}".format(
                        json.dumps(message["error"], ensure_ascii=False)))
                if "result" in message:
                    return message["result"]

        await send({"id": 1, "method": "initialize",
                    "params": {"clientInfo": {"name": "itermcraft", "version": "1"}}})
        await reply_to(1)
        await send({"method": "initialized"})
        await send({"id": 2, "method": "account/rateLimits/read"})
        return json.dumps(await reply_to(2))
