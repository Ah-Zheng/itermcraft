#!/usr/bin/env python3
"""iTerm2 Toolbelt 面板：依目前焦點 pane 在跑的工具，顯示 Claude Code、agy 或 Codex 的用量。

- 追蹤目前焦點所在的 pane：
  - Claude Code → Claude 訂閱的 5 小時／7 天用量 + 該 pane 的 context 用量
  - agy（Antigravity CLI）→ agy 各模型分組的 5 小時／7 天額度 + 該 pane 的 context 用量
  - Codex → ChatGPT 訂閱的 5 小時／7 天額度 + 該 pane 的 context 用量
  - 都不是 → 不顯示用量
- 各工具的用量都每 5 分鐘在背景更新一次，都不耗 token（見 lib/claude_usage.py、lib/agy_usage.py、lib/codex_usage.py）
- context：Claude 讀該 pane 的 transcript（見 lib/claude_context.py）；
  agy 讀 statusLine 指令留下的快取（見 lib/agy_context.py、scripts/agy/statusline.py）；
  Codex 讀該 pane 的 codex 開著的 rollout 檔尾（見 lib/codex_context.py）
- 面板是一個只聽 127.0.0.1 的小型 HTTP server，網址帶隨機 token，再註冊成 Toolbelt 的網頁工具

開啟：⌘⇧B 打開 Toolbelt，從選單 Toolbelt 勾選「Usage」。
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

import agy_context  # noqa: E402
import agy_usage  # noqa: E402
import claude_context  # noqa: E402
import claude_usage  # noqa: E402
import codex_context  # noqa: E402
import codex_usage  # noqa: E402
import pane_proc  # noqa: E402

TOOL_NAME = "Usage"
TOOL_ID = "com.itermcraft.usage-panel"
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
  .group { margin: 2px 0 6px; }
  .badge { margin-left: 6px; padding: 0 5px; border-radius: 3px; font-size: 10px; font-weight: 600;
           color: var(--ok); border: 1px solid currentColor; }
  .msg { color: var(--muted); }
  .error { color: var(--danger); white-space: pre-wrap; }
  .busy { color: var(--warn); }
  button { font: inherit; padding: 2px 8px; }
  details summary { cursor: pointer; color: var(--muted); }
  pre { white-space: pre-wrap; font: 11px Menlo, monospace; margin: 6px 0 0; }
</style></head>
<body>
<p id="none" class="msg" hidden>這個 pane 沒有在跑 Claude Code、agy 或 Codex</p>
<section id="usage-section">
  <h2 id="usage-title">用量</h2>
  <div id="usage"><p class="msg">讀取中…</p></div>
  <div class="row sub"><span id="updated"></span><button id="refresh">更新</button></div>
</section>
<section id="context-section" hidden>
  <h2>目前 pane 的 Context</h2>
  <div id="context"></div>
</section>
<section id="report-section"><details><summary>完整 /usage 報告</summary><pre id="report"></pre></details></section>
<script>
const $ = (id) => document.getElementById(id);
const TITLES = { claude: "Claude 訂閱用量", agy: "agy 額度用量", codex: "Codex 額度用量" };
let tool = null;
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
  for (const g of u.groups) {
    if (g.name) {
      const head = el("div", "label group", g.name);
      if (g.active) head.append(el("span", "badge", "使用中"));
      box.append(head);
    }
    for (const m of g.meters) box.append(meter(m.label, m.pct, m.reset ? "重置：" + m.reset : ""));
  }
  if (!u.groups.length) box.append(el("p", u.error ? "error" : "msg", u.error || "第一次讀取中，約需數秒…"));
  else if (u.error) box.append(el("p", "error", "最近一次更新失敗：" + u.error));

  let text = "";
  if (u.updated_at) {
    text = "更新於 " + new Date(u.updated_at * 1000).toLocaleTimeString();
    if (u.stale) text += "（已過期）";
  }
  if (u.refreshing) text = "更新中…";
  $("updated").textContent = text;
  $("report").textContent = u.report || "";
  $("report-section").hidden = !u.report;
}

function renderContext(c) {
  const box = $("context");
  box.replaceChildren();
  if (!c) return;
  if (c.missing) {
    box.append(el("p", "msg", "agy 還沒回報 context：需要設定 statusLine（見 README），設定後等狀態列重畫一次"));
    return;
  }
  if (c.pct === undefined) {
    box.append(el("p", "msg", c.busy ? "工作中，還沒有用量資料" : "還沒有用量資料（等第一則回覆）"));
    return;
  }
  box.append(meter(c.model_name, c.pct, c.tokens_text + " / " + c.window_text));
  if (c.busy) box.append(el("div", "sub busy", "⚙︎ 工作中"));
}

async function tick() {
  try {
    const r = await fetch("data", { cache: "no-store" });
    const d = await r.json();
    tool = d.tool;
    $("none").hidden = !!tool;
    $("usage-section").hidden = !tool;
    $("context-section").hidden = !tool || !d.context;
    if (!tool) { $("report-section").hidden = true; $("context").replaceChildren(); return; }
    $("usage-title").textContent = TITLES[tool];
    renderUsage(d.usage);
    renderContext(d.context);
  } catch (e) {
    $("updated").textContent = "連不到面板服務：" + e;
  }
}

$("refresh").onclick = async () => {
  if (!tool) return;
  $("updated").textContent = "更新中…";
  await fetch("refresh/" + tool, { method: "POST" });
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
    on_refresh：一般函式，參數是工具名稱（claude／agy／codex），觸發該工具立即更新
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
        if method == "POST" and name.startswith("refresh/"):
            self.on_refresh(name[len("refresh/"):])
            return "204 No Content", "text/plain; charset=utf-8", b""
        return "404 Not Found", "text/plain; charset=utf-8", b"not found"


def main():
    import iterm2

    usages = {"claude": claude_usage.UsageState(), "agy": agy_usage.AgyUsageState(),
              "codex": codex_usage.CodexUsageState()}
    focus = {"session_id": None}

    async def run(connection):
        app = await iterm2.async_get_app(connection)
        window = app.current_terminal_window
        if window and window.current_tab and window.current_tab.current_session:
            focus["session_id"] = window.current_tab.current_session.session_id

        async def current_pane():
            """回傳 (工具名稱, context)；pane 裡沒有工具時回傳 (None, None)。claude 優先（agy 被 Claude Code 當子代理呼叫時仍算 claude）。"""
            session = app.get_session_by_id(focus["session_id"]) if focus["session_id"] else None
            if not session:
                return None, None
            job_pid = claude_context.to_pid(await session.async_get_variable("jobPid"))
            shell_pid = claude_context.to_pid(await session.async_get_variable("pid"))
            context = claude_context.context_info(job_pid, shell_pid, WINDOW_OVERRIDE)
            if context is not None:
                return "claude", context
            job_name = await session.async_get_variable("jobName")
            agy_pid = agy_usage.find_agy_pid(job_pid, shell_pid, job_name, claude_context.child_pids)
            if agy_pid:
                return "agy", agy_context.context_info(agy_pid)
            codex_pid = pane_proc.find_cli_pid("codex", job_pid, shell_pid, job_name, claude_context.child_pids)
            if codex_pid:
                return "codex", codex_context.context_info(codex_pid)
            return None, None

        async def get_data():
            try:
                tool, context = await current_pane()
            except Exception as error:
                print("判斷 pane 失敗 session={!r}: {!r}".format(focus["session_id"], error))
                tool, context = None, None
            usage = usages[tool].snapshot() if tool else None
            if tool == "agy" and context:
                # agy 的額度分好幾組，這個 pane 目前所用模型的那一組排最前面並標示使用中
                usage["groups"] = agy_usage.mark_active_group(usage["groups"], context.get("model_name"))
            return {"tool": tool, "usage": usage, "context": context}

        def on_refresh(tool):
            if tool in usages:
                asyncio.get_running_loop().create_task(usages[tool].refresh())

        async def track_focus():
            async with iterm2.FocusMonitor(connection) as monitor:
                while True:
                    update = await monitor.async_get_next_update()
                    session = None
                    # 同一分頁內換 pane、換分頁、換視窗是三種不同事件，都要跟著切換
                    if update.active_session_changed:
                        focus["session_id"] = update.active_session_changed.session_id
                        continue
                    if update.selected_tab_changed:
                        tab = app.get_tab_by_id(update.selected_tab_changed.tab_id)
                        session = tab and tab.current_session
                    elif update.window_changed:
                        window = app.get_window_by_id(update.window_changed.window_id)
                        session = window and window.current_tab and window.current_tab.current_session
                    if session:
                        focus["session_id"] = session.session_id

        panel = PanelServer(get_data, on_refresh)
        await panel.start()
        await iterm2.tool.async_register_web_view_tool(connection, TOOL_NAME, TOOL_ID, False, panel.url)

        loop = asyncio.get_running_loop()
        for state in usages.values():
            loop.create_task(state.poll_forever())
        loop.create_task(track_focus())

    iterm2.run_forever(run)


if __name__ == "__main__":
    main()
