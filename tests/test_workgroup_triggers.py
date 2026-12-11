"""sync-workgroup-triggers.py 的純函式測試，以及 profiles/ 裡的 triggers 是否還在。"""

import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..")

spec = importlib.util.spec_from_file_location(
    "sync_workgroup_triggers", os.path.join(REPO, "scripts", "sync-workgroup-triggers.py"))
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

ENTER = {"action": "iTermEnterWorkgroupTrigger", "parameter": "builtin.claudeCode"}
EXIT = {"action": "iTermExitWorkgroupTrigger", "parameter": ""}
OTHER = {"action": "HighlightTrigger", "regex": "error"}


class WorkgroupTriggerTests(unittest.TestCase):
    def test_filters_only_workgroup_triggers(self):
        self.assertEqual(sync.workgroup_triggers([OTHER, ENTER, EXIT]), [ENTER, EXIT])
        self.assertEqual(sync.workgroup_triggers(None), [])

    def test_replace_keeps_other_triggers(self):
        new_enter = dict(ENTER, matchType=200)
        self.assertEqual(
            sync.replace_workgroup_triggers([ENTER, OTHER, EXIT], [new_enter]),
            [OTHER, new_enter],
        )

    def test_comparison_ignores_key_order(self):
        reordered = dict(reversed(list(ENTER.items())))
        self.assertEqual(sync.to_json([reordered]), sync.to_json([ENTER]))

    def test_itermcraft_profile_enters_claude_code_workgroup(self):
        with open(os.path.join(REPO, "profiles", "itermcraft.json"), encoding="utf-8") as f:
            profile = json.load(f)["Profiles"][0]
        triggers = sync.workgroup_triggers(profile.get("Triggers"))
        self.assertIn("builtin.claudeCode", [t.get("parameter") for t in triggers])


if __name__ == "__main__":
    unittest.main()
