#!/usr/bin/env python3
"""iTerm2 Toolbelt 面板：Claude 訂閱 5 小時／7 天用量 + 目前 pane 的 context 用量。

- 5h／7d：每 5 分鐘在背景跑一次 `claude -p /usage`（不耗 token，見 lib/claude_usage.py）
- context：追蹤目前焦點所在的 pane，讀該 pane 裡 Claude Code 的 transcript（見 lib/claude_context.py）
- 面板是一個只聽 127.0.0.1 的小型 HTTP server，網址帶隨機 token，再註冊成 Toolbelt 的網頁工具

開啟：⌘⇧B 打開 Toolbelt，從選單 Toolbelt 勾選「Claude」。
環境變數：
  ITERMCRAFT_USAGE_REFRESH   5h／7d 更新間隔（秒），預設 300
  ITERMCRAFT_CONTEXT_WINDOW  手動指定 context 上限（預設依模型自動判斷）
"""

import asyncio
import json
import os
import secrets
import sys

# 本檔透過軟連結放在 iTerm2 的 AutoLaunch，共用模組在專案的 scripts/lib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "lib"))

import claude_context  # noqa: E402
import claude_usage  # noqa: E402

TOOL_NAME = "Claude"
TOOL_ID = "com.itermcraft.claude-panel"
WINDOW_OVERRIDE = claude_context.parse_window(os.environ.get("ITERMCRAFT_CONTEXT_WINDOW", ""))

PAGE = r"""<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<style>
  :root { color-scheme: light dark; --muted: #8a8f98; --track: rgba(127,127,127,.22);
          --ok: #3fb950; --warn: #d29922; --danger: #f85149; }
  body { font: 12px -apple-system, BlinkMacSystemFont, sans-serif; margin: 10px; }
  section { margin-bottom: 14px; }
  h2 { font-size: 11px; font-weight: 600; color: var(--muted); text-transform: uppercase;
       letter-spacing: .06em; margin: 0 0 6px; }
  .row { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
  .label { font-weight: 600; }
  .pct { font-variant-numeric: tabular-nums; font-weight: 600; }
  .bar { height: 6px; border-radius: 3px; background: var(--track); margin: 4px 0 2px; overflow: hidden; }
  .fill { height: 100%; border-radius: 3px; width: 0; transition: width .3s; }
  .sub { color: var(--muted); font-size: 11px; }
  .item { margin-bottom: 10px; }
  .msg { color: var(--muted); }
  .error { color: var(--danger); white-space: pre-wrap; }
  .busy { color: var(--warn); }
  button { font: inherit; padding: 2px 8px; }
  details summary { cursor: pointer; color: var(--muted); }
  pre { white-space: pre-wrap; font: 11px Menlo, monospace; margin: 6px 0 0; }
</style></head>
<body>
<section>
  <h2>訂閱用量</h2>
  <div id="usage"><p class="msg">讀取中…</p></div>
  <div class="row sub"><span id="updated"></span><button id="refresh">更新</button></div>
</section>
<section>
  <h2>目前 pane 的 Context</h2>
  <div id="context"><p class="msg">讀取中…</p></div>
</section>
<section><details><summary>完整 /usage 報告</summary><pre id="report"></pre></details></section>
<script>
const $ = (id) => document.getElementById(id);
const color = (p) => p >= 80 ? "var(--danger)" : p >= 50 ? "var(--warn)" : "var(--ok)";

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function meter(label, pct, sub) {
  const box = el("div", "item");
  const row = el("div", "row");
  row.append(el("span", "label", label), el("span", "pct", pct + "%"));
  const bar = el("div", "bar"), fill = el("div", "fill");
  fill.style.width = Math.min(100, pct) + "%";
  fill.style.background = color(pct);
  bar.append(fill);
  box.append(row, bar);
  if (sub) box.append(el("div", "sub", sub));
  return box;
}

function renderUsage(u) {
  const box = $("usage");
  box.replaceChildren();
  if (u.session) box.append(meter("5 小時", u.session.pct, u.session.reset ? "重置：" + u.session.reset : ""));
  if (u.week) box.append(meter("7 天（所有模型）", u.week.pct, u.week.reset ? "重置：" + u.week.reset : ""));
  if (!u.session && !u.week) box.append(el("p", u.error ? "error" : "msg", u.error || "第一次讀取中，約需數秒…"));
  else if (u.error) box.append(el("p", "error", "最近一次更新失敗：" + u.error));

  let text = "";
  if (u.updated_at) {
    text = "更新於 " + new Date(u.updated_at * 1000).toLocaleTimeString();
    if (u.stale) text += "（已過期）";
  }
  if (u.refreshing) text = "更新中…";
  $("updated").textContent = text;
  $("report").textContent = u.report || "";
}

function renderContext(c) {
  const box = $("context");
  box.replaceChildren();
  if (!c) { box.append(el("p", "msg", "這個 pane 沒有在跑 Claude Code")); return; }
  if (c.pct === undefined) {
    box.append(el("p", "msg", c.busy ? "Claude 工作中，還沒有用量資料" : "還沒有用量資料（等第一則回覆）"));
    return;
  }
  box.append(meter(c.model_name, c.pct, c.tokens_text + " / " + c.window_text));
  if (c.busy) box.append(el("div", "sub busy", "⚙︎ 工作中"));
}

async function tick() {
  try {
    const r = await fetch("data", { cache: "no-store" });
    const d = await r.json();
    renderUsage(d.usage);
    renderContext(d.context);
  } catch (e) {
    $("updated").textContent = "連不到面板服務：" + e;
  }
}

$("refresh").onclick = async () => {
  $("updated").textContent = "更新中…";
  await fetch("refresh", { method: "POST" });
  tick();
};
tick();
setInterval(tick, 2000);
</script>
</body></html>
"""


class PanelServer:
    """只聽 127.0.0.1 的極簡 HTTP server。所有路徑都要帶隨機 token 前綴。

    get_data：async 函式，回傳要給頁面的 dict
    on_refresh：一般函式，觸發立即更新
    """

    def __init__(self, get_data, on_refresh):
        self.get_data = get_data
        self.on_refresh = on_refresh
        self.token = secrets.token_urlsafe(16)
        self.port = None

    @property
    def url(self):
        return "http://127.0.0.1:{}/{}/".format(self.port, self.token)

    async def start(self):
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def _handle(self, reader, writer):
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            method, path, _ = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ", 2)
            status, ctype, body = await self._route(method, path.split("?", 1)[0])
        except Exception as error:  # 壞掉的請求只回錯誤，不能讓 server 掛掉
            status, ctype, body = "400 Bad Request", "text/plain; charset=utf-8", repr(error).encode()
        writer.write(
            "HTTP/1.1 {}\r\nContent-Type: {}\r\nContent-Length: {}\r\n"
            "Cache-Control: no-store\r\nConnection: close\r\n\r\n".format(status, ctype, len(body)).encode()
            + body
        )
        try:
            await writer.drain()
        finally:
            writer.close()

    async def _route(self, method, path):
        prefix = "/{}/".format(self.token)
        if not path.startswith(prefix):
            return "404 Not Found", "text/plain; charset=utf-8", b"not found"
        name = path[len(prefix):]
        if method == "GET" and name == "":
            return "200 OK", "text/html; charset=utf-8", PAGE.encode("utf-8")
        if method == "GET" and name == "data":
            data = await self.get_data()
            return "200 OK", "application/json; charset=utf-8", json.dumps(data, ensure_ascii=False).encode("utf-8")
        if method == "POST" and name == "refresh":
            self.on_refresh()
            return "204 No Content", "text/plain; charset=utf-8", b""
        return "404 Not Found", "text/plain; charset=utf-8", b"not found"


def main():
    import iterm2

    usage = claude_usage.UsageState()
    focus = {"session_id": None}

    async def run(connection):
        app = await iterm2.async_get_app(connection)
        window = app.current_terminal_window
        if window and window.current_tab and window.current_tab.current_session:
            focus["session_id"] = window.current_tab.current_session.session_id

        async def current_context():
            session = app.get_session_by_id(focus["session_id"]) if focus["session_id"] else None
            if not session:
                return None
            job_pid = claude_context.to_pid(await session.async_get_variable("jobPid"))
            shell_pid = claude_context.to_pid(await session.async_get_variable("pid"))
            return claude_context.context_info(job_pid, shell_pid, WINDOW_OVERRIDE)

        async def get_data():
            try:
                context = await current_context()
            except Exception as error:
                print("讀取 context 失敗 session={!r}: {!r}".format(focus["session_id"], error))
                context = None
            return {"usage": usage.snapshot(), "context": context}

        def on_refresh():
            asyncio.get_running_loop().create_task(usage.refresh())

        async def track_focus():
            async with iterm2.FocusMonitor(connection) as monitor:
                while True:
                    update = await monitor.async_get_next_update()
                    if update.active_session_changed:
                        focus["session_id"] = update.active_session_changed.session_id

        panel = PanelServer(get_data, on_refresh)
        await panel.start()
        await iterm2.tool.async_register_web_view_tool(connection, TOOL_NAME, TOOL_ID, False, panel.url)

        loop = asyncio.get_running_loop()
        loop.create_task(usage.poll_forever())
        loop.create_task(track_focus())

    iterm2.run_forever(run)


if __name__ == "__main__":
    main()
