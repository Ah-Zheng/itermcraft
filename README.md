# itermcraft

個人 iTerm2 客製化專案：用 Git 管理 Profile、配色、背景圖與 Python API 腳本，換電腦跑一次 `install.sh` 就能還原。

## 結構

```
itermcraft/
├── profiles/              # Dynamic Profiles（JSON）
├── scripts/AutoLaunch/    # Python API 腳本，隨 iTerm2 啟動
├── scripts/lib/           # 腳本共用模組（不會被連結或執行）
├── scripts/agy/           # agy 的 statusLine 指令
├── scripts/sync-workgroup-triggers.py
├── tests/                 # 回歸測試（fixtures/ 存各版 CLI 的 /usage 輸出）
├── colors/                # 配色檔 .itermcolors
├── backgrounds/           # 背景圖（private/ 不進 Git）
└── install.sh
```

## 安裝

```bash
./install.sh --dry-run   # 先看會做什麼
./install.sh             # 安裝
./install.sh --uninstall # 移除軟連結、還原 agy statusLine
```

- 只對 `profiles/`、`scripts/AutoLaunch/` 的個別檔案建軟連結；`backgrounds/` 整個資料夾連到 `~/Library/Application Support/iTerm2/itermcraft-backgrounds`。
- 目標已有同名檔案時，先備份成 `*.bak.時間戳`。
- 有裝 agy 時，會把 `~/.gemini/antigravity-cli/settings.json` 的 `statusLine` 指向 `scripts/agy/statusline.py`（先備份）。已設別的 statusLine 就不覆蓋；還沒裝 agy 就略過，裝好後再跑一次。
- 配色檔需手動匯入：**Settings → Profiles → Colors → Color Presets…**。

## Dynamic Profiles

- 每個 Profile 要有 `Name` 和唯一 `Guid`（用 `uuidgen` 產生）；沒寫的欄位繼承預設 Profile。
- 要改設定就直接改 `profiles/` 的 JSON。**不要**在介面上把它標成 `Rewritable`，iTerm2 寫回時會丟掉背景圖、狀態列等欄位。
- **已被寫回時**：
  1. `rm ~/Library/Application\ Support/iTerm2/DynamicProfiles/<檔名>.json`
  2. `git checkout profiles/<檔名>.json`
  3. `./install.sh`
  - 若它原本是預設 profile，要再設回來。
- 改了 JSON 但 iTerm2 沒反應：對 `DynamicProfiles/` 裡的軟連結 `touch -h`。
- 路徑一律用 `~/` 開頭，不要寫 `/Users/帳號/`。

## 背景圖

- 路徑固定寫 `~/Library/Application Support/iTerm2/itermcraft-backgrounds/檔名`。
- 每張壓縮到 1 MB 內（Git 會保留歷史版本）。
- 只 commit 自己拍或可散布的圖；來源不明的放 `backgrounds/private/`（已在 `.gitignore`）。

## Python API 腳本

1. **Settings → General → Magic** 開啟 **Enable Python API**。
2. 新腳本先放 iTerm2 的 `Scripts/` 手動執行，沒問題再移進 `scripts/AutoLaunch/`。
3. 執行紀錄：**Scripts → Manage → Console**。

### 管理 Claude Code session

用 iTerm2 3.7 內建的 [Session Status](https://iterm2.com/documentation-session-status.html)：`⌘⇧B` 開 Toolbelt，從 **Toolbelt** 選單勾選即可，不需自製腳本。

### Claude Code Workgroup

`profiles/itermcraft.json` 內建 Enter/Exit Workgroup triggers，前景程式是 `claude` 時自動進入 [Workgroup](https://iterm2.com/documentation-workgroups.html)。

- 每台 Mac 先裝一次：**iTerm2 → Install Claude Code Integration**。
- iTerm2 改版後不會自動進入時：
  1. **Reinstall Claude Code Integration**，選 profile 時勾 `Default`
  2. 跑 `scripts/sync-workgroup-triggers.py` 比對，`--write` 寫進 JSON
  3. `python3 -m unittest discover tests` 後 commit

### usage_panel.py：Toolbelt 用量面板

依目前焦點 pane 在跑的工具，顯示該工具的用量與 context：

| pane 在跑 | 顯示 |
|---|---|
| Claude Code | 5 小時／7 天用量 + context 用量 |
| agy | 各模型組的 5 小時／7 天額度（使用中的排最前）+ context 用量 |
| Codex | ChatGPT 訂閱的 5 小時／7 天額度 + context 用量 |
| 其他 | 不顯示 |

- **開啟**：`⌘⇧B` → **Toolbelt** 選單勾選 **Usage**。
- **顏色**：綠 < 50%、黃 ≥ 50%、紅 ≥ 80%。
- **更新**：每 5 分鐘背景跑 `claude -p /usage`、`agy -p /usage --output-format json`、`codex app-server`（JSON-RPC `account/rateLimits/read`）（都是本機或帳號查詢，不耗 token）；也可按「更新」立即重讀。
- **Codex**：只支援 ChatGPT 登入（API key 登入沒有訂閱額度，會顯示錯誤）。有多組額度時，主要的 `codex` 排最前面。
- **Claude context**：從 `~/.claude/sessions/<pid>.json` 找到 session，讀 transcript 最後一則回覆的 usage。不需 hook 或 statusLine。
- **Codex context**：用 `lsof` 找出該 pane 的 codex 開著的 `~/.codex/sessions/**/rollout-*.jsonl`，讀檔尾最後一筆 `token_count`（`last_token_usage.total_tokens` ÷ `model_context_window`，先各扣 12k 固定開銷，與 `/status` 的「N% left」一致）。不需設定。
- **agy context**：靠 `scripts/agy/statusline.py` 把精簡資訊（不含 email 等）寫到 `~/Library/Caches/itermcraft/agy-statusline/<pid>.json`。`install.sh` 會自動設定；手動設定則在 agy 執行：
  ```
  /statusline <專案路徑>/scripts/agy/statusline.py
  ```
  這會取代 agy 內建狀態列；想並列就在 `statusLine` 加 `"stack_with_default": true`，`/statusline delete` 可還原。`agy -p` 不會執行 statusLine。
- **環境變數**：`ITERMCRAFT_USAGE_REFRESH`（更新秒數，預設 300）、`ITERMCRAFT_CONTEXT_WINDOW`（手動指定 context 上限，預設依模型判斷）。
- **限制**：`/usage` 文字格式、agy 的 JSON、Codex app-server 協定、Claude transcript 都不是公開 API，改版可能失效（面板會顯示錯誤，細節看 Console）。修法：把新版輸出存進 `tests/fixtures/`（Codex 的回應先刪掉 `accountId` 再存）、在 `tests/test_usage_parsers.py` 加預期值，跑 `python3 -m unittest discover tests` 修到全過。

參考：[Dynamic Profiles](https://iterm2.com/documentation-dynamic-profiles.html) · [Python API](https://iterm2.com/python-api/)
