#!/usr/bin/env bash
# itermcraft 安裝腳本：把專案內的檔案以軟連結安裝到 iTerm2 讀取的位置。
#
# 用法：
#   ./install.sh              安裝（建軟連結）
#   ./install.sh --dry-run    只印出會做什麼，不動檔案
#   ./install.sh --uninstall  移除本專案建立的軟連結
#
# 環境變數：
#   ITERM2_SUPPORT_DIR  iTerm2 支援目錄，預設 ~/Library/Application Support/iTerm2（測試時可改指向暫存目錄）

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SUPPORT_DIR="${ITERM2_SUPPORT_DIR:-$HOME/Library/Application Support/iTerm2}"

MODE="install"
case "${1:-}" in
    "") ;;
    --dry-run) MODE="dry-run" ;;
    --uninstall) MODE="uninstall" ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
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

echo "完成（模式：${MODE}）"
