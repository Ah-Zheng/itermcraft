# itermcraft

個人 iTerm2 客製化專案：用 Git 管理 Profile、配色、背景圖與 Python API 腳本，換電腦時跑一次安裝腳本就能還原。

## 結構

```
itermcraft/
├── profiles/              # Dynamic Profiles（JSON），連結到 iTerm2/DynamicProfiles/
├── scripts/AutoLaunch/    # Python API 腳本，連結到 iTerm2/Scripts/AutoLaunch/，隨 iTerm2 啟動
├── scripts/lib/           # AutoLaunch 腳本共用的模組（不會被連結、不會自動執行）
├── scripts/agy/           # agy 的自訂 statusLine 指令（由 install.sh 寫進 agy 設定，不會被連結）
├── scripts/sync-workgroup-triggers.py  # 比對／同步 profile 的 Claude Code Workgroup triggers
├── tests/                 # 回歸測試：用量解析（fixtures/ 存各版 CLI 的真實 /usage 輸出）、Workgroup triggers
├── colors/                # 配色檔 .itermcolors（手動匯入）
├── backgrounds/           # 背景圖，整個資料夾連結到 iTerm2/itermcraft-backgrounds
│   └── private/           # 私人圖片，不進 Git
└── install.sh             # 建立軟連結
```

## 安裝

```bash
./install.sh --dry-run   # 先看會做什麼
./install.sh             # 安裝
./install.sh --uninstall # 移除本專案建立的軟連結、還原 agy statusLine
```

- 安裝腳本只會對 `profiles/`、`scripts/AutoLaunch/` 裡的**個別檔案**建軟連結，不會覆蓋整個資料夾。
- `backgrounds/` 則是整個資料夾連結到 `~/Library/Application Support/iTerm2/itermcraft-backgrounds`。
- 目標位置已有同名檔案時，會先改名成 `*.bak.時間戳` 備份。
- 有安裝 agy 時，會把 `~/.gemini/antigravity-cli/settings.json` 的 `statusLine` 指向本專案的 `scripts/agy/statusline.py`（Usage 面板的 agy context 用），改之前同樣備份成 `*.bak.時間戳`。已經設了別的自訂 statusLine 就不覆蓋，只提醒；指向舊位置的 itermcraft `statusline.py`（例如專案搬家）會自動改到新位置。還沒裝 agy 就略過，裝好後再跑一次即可。
- 配色檔不會自動安裝，需要在 **Settings → Profiles → Colors** 的 **Color Presets…** 選單手動匯入 `.itermcolors`。（[Colors 設定](https://iterm2.com/documentation-preferences-profiles-colors.html)）

## Dynamic Profiles 注意事項

- 每個 Profile 必須有 `Name` 和唯一的 `Guid`。新增 Profile 時用 `uuidgen` 產生新的 Guid。
- 沒寫的欄位會從預設 Profile 繼承；可用 `Dynamic Profile Parent Name` 指定別的父 Profile。
- 在 Settings 介面修改 Dynamic Profile，預設**不會寫回** JSON 檔。建議先在一般 Profile 調好，再用 **Other Actions → Save Profile as JSON** 匯出，把要的欄位整理進 `profiles/`。
- **不要**在介面上把 Dynamic Profile 標記為可寫（`Rewritable`）。實測 iTerm2 寫回時只留下少數欄位，背景圖、狀態列等設定會從 JSON 檔消失。要改設定就直接改 `profiles/` 裡的 JSON。
- **已經被寫回時**：只 `git checkout` 不夠，iTerm2 記憶體裡的 profile 仍是可寫，重新讀取時會再寫回一次。正確順序：
  1. `rm ~/Library/Application\ Support/iTerm2/DynamicProfiles/<檔名>.json`（只刪連結，讓 iTerm2 忘掉這個 profile）
  2. `git checkout profiles/<檔名>.json`
  3. `./install.sh` 重新連結
  - 如果這個 profile 原本是預設 profile，第 1 步會讓預設改成別的 profile，要再設回來。
- 改了專案裡的 JSON 但 iTerm2 沒反應時，`touch -h` 一下 `DynamicProfiles/` 裡的軟連結：iTerm2 監看的是該資料夾，改軟連結指向的檔案不一定會觸發重新讀取。
- 各台 Mac 的帳號名稱不同，路徑一律用 `~/` 開頭，不要寫 `/Users/帳號/`。背景圖路徑已實測可用 `~`；其他欄位（例如初始目錄）要用之前先實測。

## 背景圖

- **路徑**：Profile 引用背景圖時，一律用固定路徑 `~/Library/Application Support/iTerm2/itermcraft-backgrounds/檔名`（JSON 裡直接寫 `~`，iTerm2 會展開），不要直接指向專案資料夾，這樣專案放在哪裡、帳號叫什麼都不影響。
- **大小**：Git 會保留每個版本的圖片，刪掉的圖也還留在歷史裡。每張建議壓縮到 1 MB 以內；終端背景通常會調淡，不需要高畫質。
- **版權**：只 commit 自己拍的或授權允許散布的圖片。來源不明的桌布放在 `backgrounds/private/`，這個資料夾已列入 `.gitignore`，只留在本機，但一樣可以透過固定路徑引用。

參考：[Dynamic Profiles](https://iterm2.com/documentation-dynamic-profiles.html) · [Python API](https://iterm2.com/python-api/)

## Python API 腳本

1. 在 **Settings → General → Magic** 開啟 **Enable Python API**。
2. 新腳本先放在 iTerm2 的 `Scripts/` 從選單手動執行，確認沒問題再移進本專案的 `scripts/AutoLaunch/`。
3. 執行紀錄看 **Scripts → Manage → Console**。

### 統管所有 Claude Code session：用內建 Session Status

iTerm2 3.7 起內建 [Session Status](https://iterm2.com/documentation-session-status.html)（中文介面為「工作階段狀態」）：分頁色點與副標題、Toolbelt 側欄清單（需要處理的排前面、附快捷鍵）、Cockpit 視窗與狀態通知。`⌘⇧B` 開 Toolbelt 後從 **Toolbelt** 選單勾選即可。

- 2026-12-11 實測（iTerm2 3.7.9）：組織設了 `allowManagedHooksOnly`、`settings.json` 裡官方整合的 `cc-status` hooks 不會執行，也沒有任何自製腳本，Claude Code 的 `working`／`waiting` 狀態仍會正確顯示，不需要自己偵測。
- 曾做過自製偵測腳本 `agent_monitor.py`，確認內建功能可用後已移除（見 Git 歷史）。

### Claude Code Workgroup：跑 claude 時自動進入

iTerm2 3.7 的 [Workgroups](https://iterm2.com/documentation-workgroups.html) 把主 session、diff viewer、code review session 綁成一組。`profiles/itermcraft.json` 已內建 Enter/Exit Workgroup triggers，前景程式是 `claude` 時自動進入、結束時退出。

- **每台 Mac 先裝一次整合**：**iTerm2 → Install Claude Code Integration**。workgroup（ID 固定為 `builtin.claudeCode`）與 Claude Code hook 是各台各自安裝的，profile 裡的 triggers 只負責觸發。
- **為什麼 triggers 寫在 JSON 裡**：itermcraft 是非 Rewritable 的 Dynamic Profile，安裝精靈加的 triggers 只存在記憶體，重新讀取 JSON 時就消失。
- **iTerm2 改版後不會自動進入時**：triggers 是 iTerm2 內部格式，可能隨版本改變。
  1. **iTerm2 → Reinstall Claude Code Integration**，選 profile 時勾 `Default`（一般 profile，iTerm2 會存下最新格式）
  2. `scripts/sync-workgroup-triggers.py` 比對差異，`--write` 寫進 JSON（只換 Workgroup triggers，其他 triggers 保留）
  3. `python3 -m unittest discover tests` 後 commit

### usage_panel.py：Toolbelt 的 Claude／agy 用量面板

依**目前焦點 pane** 在跑的工具切換內容，只顯示該工具的用量：

| pane 在跑 | 顯示 |
|---|---|
| Claude Code | Claude 訂閱的 **5 小時／7 天用量** + 該 pane 的 **context 用量** |
| agy（Antigravity CLI） | 各模型分組（Gemini、Claude and GPT）的 **5 小時／7 天額度**，目前所用模型那組排最前面並標示「使用中」 + 該 pane 的 **context 用量**（需設定 statusLine，見下方） |
| 其他 | 不顯示用量 |

Claude Code 透過 `agy -p` 把 agy 當子代理呼叫時，前景仍是 Claude Code，所以顯示 Claude。

- **開啟**：`⌘⇧B` 打開 Toolbelt，從選單 **Toolbelt** 勾選 **Usage**。
- **顯示**：
  - 用量：5 小時與 7 天的使用率進度條與重置時間（agy 回報的是剩餘比例，換算成已用比例，跟 Claude 一致）。按「更新」會立即重新讀取目前工具的用量；底下可展開完整 `/usage` 報告，Claude 的報告包含近 24 小時／7 天的 token 主要花在哪裡。
  - 目前 pane 的 context：模型、使用率、已用／上限 token，正在工作時標示 `⚙︎ 工作中`。切換 pane 後約 2 秒內更新。
  - 顏色：綠色未滿 50%、黃色 50% 以上、紅色 80% 以上。
- **原理**：
  - 5h／7d：每 5 分鐘在背景跑一次 `claude -p /usage` 並解析輸出（`scripts/lib/claude_usage.py`）。`/usage` 是本機指令，不會呼叫模型、不耗 token（已實測：連跑兩次，request 計數不變）。iTerm2 內建的 AI Usage 元件只顯示週用量，會丟掉 `Current session` 那行，所以另外做。
  - agy：每 5 分鐘在背景跑一次 `agy -p /usage --output-format json`，讀 `command.data.groups[].buckets[]`（`scripts/lib/agy_usage.py`）。同樣不耗 token（已實測：`num_turns` 0、`total_tokens` 0、沒有建立 conversation）。執行檔除了 PATH 也會找 `~/.antigravity/antigravity/bin`。
  - 判斷 pane：先找 Claude Code 的 session 檔；找不到時，前景程式名稱（iTerm2 的 `jobName`）或其子程序是 `agy` 就當成 agy。
  - 兩邊的背景輪詢骨架共用 `scripts/lib/usage_poll.py`。
  - Claude 的 context：由 pane 前景程式的 PID 對到 `~/.claude/sessions/<pid>.json`，再讀 `~/.claude/projects/*/<sessionId>.jsonl` 最後一則主對話回覆的 usage（`scripts/lib/claude_context.py`）。
  - agy 的額度分組：`/usage` 每組附有模型清單，拿 statusLine 回報的模型名稱（去掉 `(Medium)` 這類思考強度）比對，把該組排到最前面並標示「使用中」；還不知道模型或比對不到時照原順序、不標示。
  - agy 的 context：agy 不會留下以 PID 命名的 session 檔，改由自訂 statusLine 指令 `scripts/agy/statusline.py` 接收 agy 傳來的 JSON，以父程序（即 agy）的 PID 寫一份精簡快取到 `~/Library/Caches/itermcraft/agy-statusline/<pid>.json`，面板再用 pane 的 PID 讀回（`scripts/lib/agy_context.py`）。快取只留模型、context 數字與狀態，payload 裡的 email 等不會寫入；已結束的 agy 留下的檔案會自動清掉。
  - 面板本身是只聽 `127.0.0.1` 的小型 HTTP server，網址帶每次啟動隨機產生的 token，再用 `async_register_web_view_tool` 註冊成 Toolbelt 工具。
  - Claude 那邊不需要 hook 或 statusLine，組織鎖住也能用。
- **環境變數**：`ITERMCRAFT_USAGE_REFRESH`（Claude 與 agy 用量的更新間隔秒數，預設 300）、`ITERMCRAFT_CONTEXT_WINDOW`（手動指定 context 上限，預設依模型判斷：4.6 之後 1M，更舊 200K）。
- **agy 的 statusLine 設定**（agy context 才需要）：`install.sh` 會自動設定（見〈安裝〉）；要手動設定的話，在 agy 裡執行一次
  ```
  /statusline <專案路徑>/scripts/agy/statusline.py
  ```
  設定會寫進 `~/.gemini/antigravity-cli/settings.json` 的 `statusLine`。這個指令會取代 agy 內建的狀態列，改成顯示 `模型 · ctx 已用/上限 (百分比)`；想保留內建狀態列的話，在 `statusLine` 裡加上 `"stack_with_default": true`，兩者會上下並列。`/statusline delete` 可恢復內建狀態列。注意 print 模式（`agy -p`）不會執行 statusLine。
- **`scripts/lib/`**：面板共用的模組，`install.sh` 不會把它連進 AutoLaunch，所以不會被 iTerm2 當成獨立腳本執行；`usage_panel.py` 透過軟連結的實際路徑找到它。
- **限制**：
  - agy 的 context 在 agy 重畫狀態列時才更新；沒設 statusLine 時面板會提示。
  - Claude `/usage` 的文字格式、agy `/usage` 與 statusLine 的 JSON 結構、Claude Code 的 transcript 格式都不是公開 API，改版後可能失效，失效時面板會顯示錯誤（解析失敗會附上 CLI 版本），細節看 **Scripts → Manage → Console**。
  - 格式改版時：把新版 `/usage` 輸出存進 `tests/fixtures/`、在 `tests/test_usage_parsers.py` 加上預期值，再跑 `python3 -m unittest discover tests` 修到新舊樣本都通過，步驟寫在測試檔開頭。
  - context 在每則回覆後才更新，`/compact` 後要等下一則回覆。
