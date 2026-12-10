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
- 初始目錄等欄位存的是絕對路徑，各台 Mac 的路徑要一致。

## 背景圖

- **路徑**：Profile 引用背景圖時，一律用固定路徑 `~/Library/Application Support/iTerm2/itermcraft-backgrounds/檔名`（JSON 裡寫展開後的完整路徑），不要直接指向專案資料夾，這樣專案放在哪裡都不影響。
- **大小**：Git 會保留每個版本的圖片，刪掉的圖也還留在歷史裡。每張建議壓縮到 1 MB 以內；終端背景通常會調淡，不需要高畫質。
- **版權**：只 commit 自己拍的或授權允許散布的圖片。來源不明的桌布放在 `backgrounds/private/`，這個資料夾已列入 `.gitignore`，只留在本機，但一樣可以透過固定路徑引用。

參考：[Dynamic Profiles](https://iterm2.com/documentation-dynamic-profiles.html) · [Python API](https://iterm2.com/python-api/)

## Python API 腳本

1. 在 **Settings → General → Magic** 開啟 **Enable Python API**。
2. 新腳本先放在 iTerm2 的 `Scripts/` 從選單手動執行，確認沒問題再移進本專案的 `scripts/AutoLaunch/`。
3. 執行紀錄看 **Scripts → Manage → Console**。
