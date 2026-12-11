#!/usr/bin/env bash
# itermcraft 安裝腳本：把專案內的檔案以軟連結安裝到 iTerm2 讀取的位置，
# 並把 agy 的自訂 statusLine 指向 scripts/agy/statusline.py（Usage 面板的 agy context 用）。
#
# 用法：
#   ./install.sh              安裝（建軟連結、設定 agy statusLine）
#   ./install.sh --dry-run    只印出會做什麼，不動檔案
#   ./install.sh --uninstall  移除本專案建立的軟連結、還原 agy statusLine
#
# 環境變數：
#   ITERM2_SUPPORT_DIR   iTerm2 支援目錄，預設 ~/Library/Application Support/iTerm2（測試時可改指向暫存目錄）
#   AGY_SETTINGS_FILE    agy 設定檔，預設 ~/.gemini/antigravity-cli/settings.json（測試時可改指向暫存檔）

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SUPPORT_DIR="${ITERM2_SUPPORT_DIR:-$HOME/Library/Application Support/iTerm2}"

MODE="install"
case "${1:-}" in
    "") ;;
    --dry-run) MODE="dry-run" ;;
    --uninstall) MODE="uninstall" ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "未知參數：$1（用 --help 看用法）" >&2; exit 1 ;;
esac

# 逐檔連結：來源資料夾內的每個檔案 → iTerm2 目標資料夾
MAPPINGS=(
    "profiles|DynamicProfiles"
    "scripts/AutoLaunch|Scripts/AutoLaunch"
)

# 整個資料夾連結：來源資料夾 → iTerm2 支援目錄下的固定路徑
# Profile JSON 一律引用固定路徑，專案放在哪裡都不影響
DIR_MAPPINGS=(
    "backgrounds|itermcraft-backgrounds"
)

run() {
    if [[ "$MODE" == "dry-run" ]]; then
        echo "[dry-run] $*"
    else
        "$@"
    fi
}

link_file() {
    local src="$1" dest="$2"

    if [[ -L "$dest" && "$(readlink "$dest")" == "$src" ]]; then
        echo "略過（已連結）：$dest"
        return
    fi

    if [[ -e "$dest" || -L "$dest" ]]; then
        local backup="$dest.bak.$(date +%Y%m%d%H%M%S)"
        echo "備份既有檔案：$dest → $backup"
        run mv "$dest" "$backup"
    fi

    echo "連結：$dest → $src"
    run ln -s "$src" "$dest"
}

unlink_file() {
    local src="$1" dest="$2"

    if [[ -L "$dest" && "$(readlink "$dest")" == "$src" ]]; then
        echo "移除連結：$dest"
        rm "$dest"
    fi
}

for mapping in "${MAPPINGS[@]}"; do
    src_dir="$REPO_DIR/${mapping%%|*}"
    dest_dir="$SUPPORT_DIR/${mapping##*|}"

    [[ -d "$src_dir" ]] || continue

    if [[ "$MODE" != "uninstall" ]]; then
        run mkdir -p "$dest_dir"
    fi

    shopt -s nullglob
    for src in "$src_dir"/*; do
        name="$(basename "$src")"
        [[ "$name" == .* || "$name" == __pycache__ ]] && continue
        dest="$dest_dir/$name"

        if [[ "$MODE" == "uninstall" ]]; then
            unlink_file "$src" "$dest"
        else
            link_file "$src" "$dest"
        fi
    done
    shopt -u nullglob
done

for mapping in "${DIR_MAPPINGS[@]}"; do
    src="$REPO_DIR/${mapping%%|*}"
    dest="$SUPPORT_DIR/${mapping##*|}"

    [[ -d "$src" ]] || continue

    if [[ "$MODE" == "uninstall" ]]; then
        unlink_file "$src" "$dest"
    else
        run mkdir -p "$SUPPORT_DIR"
        link_file "$src" "$dest"
    fi
done

# agy 的自訂 statusLine：設定存在 agy 自己的 settings.json，不是軟連結，所以另外處理。
# - 沒有自訂指令，或指令是某份 itermcraft 的 statusline.py（例如專案搬家）→ 改指向本專案
# - 已經是別的自訂指令 → 不覆蓋，只提醒
# - 解除安裝時，只還原指向本專案的設定
AGY_SETTINGS="${AGY_SETTINGS_FILE:-$HOME/.gemini/antigravity-cli/settings.json}"
AGY_STATUSLINE="$REPO_DIR/scripts/agy/statusline.py"

configure_agy_statusline() {
    if [[ ! -f "$AGY_SETTINGS" ]]; then
        echo "略過 agy statusLine：找不到 ${AGY_SETTINGS}（還沒安裝或沒執行過 agy；之後再跑一次本腳本即可）"
        return
    fi
    if ! command -v python3 >/dev/null 2>&1; then
        echo "略過 agy statusLine：找不到 python3（statusline.py 也需要它）" >&2
        return
    fi

    python3 - "$MODE" "$AGY_SETTINGS" "$AGY_STATUSLINE" <<'PY' || echo "警告：agy statusLine 設定失敗，請手動設定（見 README）" >&2
import json
import os
import shutil
import sys
import time

mode, path, target = sys.argv[1:4]
OURS_SUFFIX = os.path.join("scripts", "agy", "statusline.py")

try:
    with open(path, encoding="utf-8") as f:
        settings = json.load(f)
except ValueError as error:
    sys.exit("無法解析 {}：{}（可能含註解），請手動設定".format(path, error))

line = settings.get("statusLine")
if not isinstance(line, dict):
    line = {}
current = line.get("command") or ""
is_ours = current.endswith(OURS_SUFFIX)

if mode == "uninstall":
    if current != target:
        print("略過 agy statusLine：目前不是指向本專案")
        sys.exit(0)
    line.update(type="", command="")
    action = "還原 agy statusLine（恢復內建狀態列）"
elif current == target:
    print("略過（已設定）：agy statusLine → {}".format(target))
    sys.exit(0)
elif current and not is_ours:
    print("略過 agy statusLine：已經有別的自訂指令 {}，不覆蓋。要改用本專案的請在 agy 裡執行 /statusline {}".format(current, target))
    sys.exit(0)
else:
    line.update(type="command", command=target)
    action = "設定 agy statusLine → {}".format(target)

if mode == "dry-run":
    print("[dry-run] " + action)
    sys.exit(0)

backup = "{}.bak.{}".format(path, time.strftime("%Y%m%d%H%M%S"))
n = 1
while os.path.exists(backup):  # 同一秒內跑兩次也不能蓋掉前一份備份
    backup = "{}.bak.{}-{}".format(path, time.strftime("%Y%m%d%H%M%S"), n)
    n += 1
shutil.copy2(path, backup)
settings["statusLine"] = line
tmp = path + ".itermcraft.tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(settings, f, indent=2, ensure_ascii=False)
    f.write("\n")
os.replace(tmp, path)
print("{}（原檔備份為 {}；已開著的 agy 要重開才會套用）".format(action, backup))
PY
}

configure_agy_statusline

echo "完成（模式：${MODE}）"
