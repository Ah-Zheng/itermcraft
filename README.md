# itermcraft

個人 iTerm2 客製化專案：用 Git 管理 Profile、配色、背景圖與 Python API 腳本，換電腦時跑一次安裝腳本就能還原。

## 結構

```
itermcraft/
├── profiles/              # Dynamic Profiles（JSON），連結到 iTerm2/DynamicProfiles/
├── scripts/AutoLaunch/    # Python API 腳本，連結到 iTerm2/Scripts/AutoLaunch/，隨 iTerm2 啟動
├── colors/                # 配色檔 .itermcolors（手動匯入）
├── backgrounds/           # 背景圖，整個資料夾連結到 iTerm2/itermcraft-backgrounds
│   └── private/           # 私人圖片，不進 Git
└── install.sh             # 建立軟連結
```

## 安裝

```bash
./install.sh --dry-run   # 先看會做什麼
./install.sh             # 安裝
./install.sh --uninstall # 移除本專案建立的軟連結
```

- 安裝腳本只會對 `profiles/`、`scripts/AutoLaunch/` 裡的**個別檔案**建軟連結，不會覆蓋整個資料夾。
- `backgrounds/` 則是整個資料夾連結到 `~/Library/Application Support/iTerm2/itermcraft-backgrounds`。
- 目標位置已有同名檔案時，會先改名成 `*.bak.時間戳` 備份。
- 配色檔不會自動安裝，需要在 **Settings → Profiles → Colors** 的 **Color Presets…** 選單手動匯入 `.itermcolors`。（[Colors 設定](https://iterm2.com/documentation-preferences-profiles-colors.html)）

## Dynamic Profiles 注意事項

- 每個 Profile 必須有 `Name` 和唯一的 `Guid`。新增 Profile 時用 `uuidgen` 產生新的 Guid。
- 沒寫的欄位會從預設 Profile 繼承；可用 `Dynamic Profile Parent Name` 指定別的父 Profile。
- 在 Settings 介面修改 Dynamic Profile，預設**不會寫回** JSON 檔。建議先在一般 Profile 調好，再用 **Other Actions → Save Profile as JSON** 匯出，把要的欄位整理進 `profiles/`。
- **不要**在介面上把 Dynamic Profile 標記為可寫（`Rewritable`）。實測 iTerm2 寫回時只留下少數欄位，背景圖、狀態列等設定會從 JSON 檔消失。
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

### claude_context.py：Claude Code context 用量

在每個 pane 的狀態列顯示該 pane 裡 Claude Code 的 context 用量，例如 `⚙︎ 🟢 Opus 5.5 ▓░░░░░░░░░ 7% · 69k`。

- **啟用**：itermcraft profile 已內建狀態列版面（工作目錄 + Claude Context），腳本在跑就會顯示，用 **Profiles → itermcraft** 開新分頁即可。其他 profile 要用時，到 Settings → Profiles → Session → 勾選 **Status bar enabled** → **Configure Status Bar**，把 **Claude Context** 拖進去。split pane 各自顯示自己的 Claude。
- **改設定後沒生效**：profile 的修改不會套用到改之前就開著、或用 **Edit Session…** 單獨改過的 pane，開新分頁即可，不用重開 iTerm2。
- **顯示**：`⚙︎` 代表 Claude 正在工作；🟢 未滿 50%、🟡 50% 以上、🔴 80% 以上。沒在跑 Claude 的 pane 不顯示。
- **原理**：由 pane 前景程式的 PID 對到 `~/.claude/sessions/<pid>.json`，再讀 `~/.claude/projects/*/<sessionId>.jsonl` 最後一則主對話回覆的 usage。不需要改 Claude Code 設定（statusLine 被組織鎖住也能用）。
- **限制**：
  - 讀的是 Claude Code 內部檔案格式，改版後可能失效，失效時看 Console 的錯誤。
  - 用量在每則回覆後才更新，`/compact` 後要等下一則回覆。
  - context 上限依模型自動判斷（4.6 之後 1M，更舊 200K），數字與 `/context` 對不上時，在元件設定的「Context 上限」手動填入。

### claude_usage.py：Claude 訂閱 5 小時／7 天用量

在狀態列顯示訂閱用量，例如 `5h 🟡59% ↻1:50pm · 7d 🟢10%`。

- **啟用**：itermcraft profile 的狀態列版面已內建（工作目錄 + Claude Context + Claude Usage），腳本在跑就會顯示。其他 profile 要用時，到 **Configure Status Bar** 把 **Claude Usage** 拖進去。
- **改 profile 的狀態列版面**：直接改 `profiles/itermcraft.json`，不要在介面上改（見上方 Dynamic Profiles 注意事項）。自訂元件那段 `registration request v2` 是 iTerm2 的 `RPCRegistrationRequest`（protobuf）經 base64 編碼的結果，內容要和腳本裡 `StatusBarComponent` 的註冊參數一致。
- **顯示**：`5h` 是目前 session（5 小時）用量，`↻` 後面是重置時間；`7d` 是本週所有模型的用量。🟢 未滿 50%、🟡 50% 以上、🔴 80% 以上。超過 3 個更新週期沒成功更新，會在後面標 `(舊)`。
- **點一下**：立即更新，並跳出完整的 `/usage` 報告，包含近 24 小時／7 天的 token 主要花在哪裡。
- **原理**：每 5 分鐘在背景跑一次 `claude -p /usage` 並解析輸出，所有 pane 共用同一份結果。`/usage` 是本機指令，不會呼叫模型、不耗 token（已實測：連跑兩次，request 計數不變）。不需要 hook 或 statusLine。
- **更新間隔**：用環境變數 `ITERMCRAFT_USAGE_REFRESH`（秒）調整，預設 300。
- **為什麼不用內建的 AI Usage 元件**：iTerm2 內建的 `claude_usage.sh` 只顯示週用量，會刻意丟掉 `Current session` 那行（它認為 session limit 已經取消），但實際上還有。
- **限制**：解析的是 `/usage` 給人看的文字格式，改版後可能失效，失效時狀態列顯示 `Claude 用量 ⚠︎`，原因看 Console 或點元件查看。
