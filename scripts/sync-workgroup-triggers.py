#!/usr/bin/python3
"""比對 profiles/itermcraft.json 的 Workgroup triggers 與 iTerm2 自己產生的版本。

背景：Claude Code Integration 的 Enter/Exit Workgroup triggers 是 iTerm2 的內部格式
（matchType、action 類別名稱都不是公開 API）。iTerm2 寫不回非 Rewritable 的 Dynamic Profile，
所以本專案把 triggers 直接寫在 JSON 裡；iTerm2 改版後格式可能變，要用本腳本同步。

參考來源：一般 profile（預設 Default）上由 iTerm2 安裝的 triggers。
  iTerm2 → Reinstall Claude Code Integration，選 profile 時勾 Default，就會產生最新格式。

用法：
  scripts/sync-workgroup-triggers.py           比對；一致回傳 0，不一致印出差異並回傳 1
  scripts/sync-workgroup-triggers.py --write   把參考版本寫進 JSON（只換 Workgroup triggers，其他 triggers 保留）
  --from NAME       參考的 profile 名稱，預設 Default
  --profile PATH    要比對的 JSON，預設 profiles/itermcraft.json

使用 /usr/bin/python3：讀 iTerm2 設定要用 plistlib，部分 Homebrew Python 的 pyexpat 壞掉會無法匯入。
"""

import argparse
import difflib
import json
import os
import subprocess
import sys

REPO_DIR = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
DEFAULT_PROFILE = os.path.join(REPO_DIR, "profiles", "itermcraft.json")
DYNAMIC_DIR = os.path.expanduser("~/Library/Application Support/iTerm2/DynamicProfiles")


def is_workgroup_trigger(trigger):
    return "Workgroup" in str(trigger.get("action", ""))


def workgroup_triggers(triggers):
    return [t for t in triggers or [] if is_workgroup_trigger(t)]


def replace_workgroup_triggers(triggers, new):
    """把 Workgroup triggers 換成 new，其他 triggers 保留原本順序、放在前面。"""
    return [t for t in triggers or [] if not is_workgroup_trigger(t)] + list(new)


def to_json(triggers):
    return json.dumps(triggers, indent=2, ensure_ascii=False, sort_keys=True)


def read_iterm_profiles():
    import plistlib  # 延後匯入：測試只用到上面的純函式

    out = subprocess.run(
        ["defaults", "export", "com.googlecode.iterm2", "-"],
        capture_output=True, check=True,
    ).stdout
    return plistlib.loads(out).get("New Bookmarks", [])


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help="把參考版本寫進 JSON")
    parser.add_argument("--from", dest="source", default="Default", help="參考的 profile 名稱")
    parser.add_argument("--profile", default=DEFAULT_PROFILE, help="要比對的 Dynamic Profile JSON")
    args = parser.parse_args()

    source = next((p for p in read_iterm_profiles() if p.get("Name") == args.source), None)
    if source is None:
        sys.exit("找不到 profile「{}」".format(args.source))
    expected = workgroup_triggers(source.get("Triggers"))
    if not expected:
        sys.exit("「{}」沒有 Workgroup triggers：先 iTerm2 → Reinstall Claude Code Integration，"
                 "選 profile 時勾它".format(args.source))

    with open(args.profile, encoding="utf-8") as f:
        data = json.load(f)
    changed = False
    for profile in data.get("Profiles", []):
        actual = workgroup_triggers(profile.get("Triggers"))
        if to_json(actual) == to_json(expected):
            print("一致：{}".format(profile.get("Name")))
            continue
        changed = True
        print("不一致：{}（- 檔案  + {}）".format(profile.get("Name"), args.source))
        sys.stdout.writelines(difflib.unified_diff(
            to_json(actual).splitlines(True), to_json(expected).splitlines(True), n=2))
        print()
        if args.write:
            profile["Triggers"] = replace_workgroup_triggers(profile.get("Triggers"), expected)

    if not changed:
        return 0
    if not args.write:
        print("用 --write 寫入")
        return 1

    with open(args.profile, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    # iTerm2 監看的是 DynamicProfiles 資料夾，改軟連結指向的檔案不一定會觸發重新讀取
    link = os.path.join(DYNAMIC_DIR, os.path.basename(args.profile))
    if os.path.islink(link):
        subprocess.run(["touch", "-h", link], check=False)
    print("已寫入 {}".format(os.path.relpath(args.profile, REPO_DIR)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
