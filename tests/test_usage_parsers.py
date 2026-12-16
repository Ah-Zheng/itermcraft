"""用量解析的回歸測試：tests/fixtures/ 裡存著各版 CLI 的真實 /usage 輸出。

CLI 改版、面板顯示解析失敗時（錯誤訊息會附上版本）：
  1. 把新版輸出存成 fixtures/claude-<版本>.txt 或 fixtures/agy-<版本>.json
       claude -p /usage > tests/fixtures/claude-$(claude --version | cut -d' ' -f1).txt
       agy -p /usage --output-format json > tests/fixtures/agy-$(agy --version).json
  2. 在下面的 CLAUDE_CASES／AGY_CASES 加上預期值
  3. python3 -m unittest discover tests  → 修解析直到新舊樣本全部通過

claude-legacy.txt 是依改版前 docstring 記錄的範例重建，不是原始輸出。
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "lib"))

from agy_usage import AgyUsageState  # noqa: E402
from claude_usage import UsageState, parse_usage  # noqa: E402
import codex_context  # noqa: E402
from codex_usage import CodexUsageState, window_label  # noqa: E402
from usage_poll import UsageError  # noqa: E402


def read(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


# 檔名 → parse_usage 的預期結果
CLAUDE_CASES = {
    "claude-legacy.txt": {
        "session": (59, "Dec 11 at 1:50pm"),
        "week": (10, "Dec 18 at 1am"),
    },
    "claude-2.1.345.txt": {
        "session": (3, "Dec 12 at 4:40am"),
        "week": (3, "Dec 16 at 12am"),
    },
}

# 檔名 → [(分組名稱, {window 標籤: 已用百分比}, 是否有重置時間)]
AGY_CASES = {
    "agy-1.5.29.json": [
        ("Gemini Models", {"5 小時": 0, "7 天": 41}, True),
        ("Claude and GPT models", {"5 小時": 0, "7 天": 0}, False),
    ],
}

# 檔名 → [(分組名稱, {window 標籤: 已用百分比}, 是否有重置時間)]
CODEX_CASES = {
    "codex-0.178.0.json": [(None, {"5 小時": 0, "7 天": 0}, True)],
}


class ClaudeUsageTest(unittest.TestCase):
    def test_fixtures(self):
        for name, expected in CLAUDE_CASES.items():
            with self.subTest(fixture=name):
                self.assertEqual(parse_usage(read(name)), expected)

    def test_every_fixture_has_a_case(self):
        files = {f for f in os.listdir(FIXTURES) if f.startswith("claude-")}
        self.assertEqual(files, set(CLAUDE_CASES))

    def test_tolerates_reordered_and_extra_segments(self):
        text = "\x1b[1m● Current session:\x1b[0m 7% used · resets Jan 2 at 3pm (UTC) · 1h of 5h"
        self.assertEqual(parse_usage(text), {"session": (7, "Jan 2 at 3pm")})

    def test_ignores_per_model_week(self):
        text = "Current week (Sonnet only): 50% used · resets Dec 16 at 12am"
        self.assertEqual(parse_usage(text), {})

    def test_report_starts_at_first_meter(self):
        _, report = UsageState().parse(read("claude-2.1.345.txt"))
        self.assertTrue(report.startswith("Current session:"))

    def test_unparseable_output_raises(self):
        with self.assertRaises(UsageError):
            UsageState().parse("Usage is not available right now")


class AgyUsageTest(unittest.TestCase):
    def test_fixtures(self):
        for name, expected in AGY_CASES.items():
            with self.subTest(fixture=name):
                groups, report = AgyUsageState().parse(read(name))
                actual = [
                    (g["name"], {m["label"]: m["pct"] for m in g["meters"]},
                     any(m["reset"] for m in g["meters"]))
                    for g in groups
                ]
                self.assertEqual(actual, expected)
                self.assertTrue(report)

    def test_every_fixture_has_a_case(self):
        files = {f for f in os.listdir(FIXTURES) if f.startswith("agy-")}
        self.assertEqual(files, set(AGY_CASES))

    def test_missing_groups_raises(self):
        with self.assertRaises(UsageError):
            AgyUsageState().parse(json.dumps({"command": {"data": {}}}))


class CodexUsageTest(unittest.TestCase):
    def test_fixtures(self):
        for name, expected in CODEX_CASES.items():
            with self.subTest(fixture=name):
                groups, report = CodexUsageState().parse(read(name))
                actual = [
                    (g["name"], {m["label"]: m["pct"] for m in g["meters"]},
                     any(m["reset"] for m in g["meters"]))
                    for g in groups
                ]
                self.assertEqual(actual, expected)
                self.assertIn("team", report)

    def test_every_fixture_has_a_case(self):
        files = {f for f in os.listdir(FIXTURES) if f.startswith("codex-") and f.endswith(".json")}
        self.assertEqual(files, set(CODEX_CASES))

    def test_multiple_limits_main_first_and_named(self):
        def snap(limit_id, name, used):
            return {"limitId": limit_id, "limitName": name, "planType": "pro",
                    "primary": {"usedPercent": used, "windowDurationMins": 300, "resetsAt": 1797452285}}
        data = {"rateLimitsByLimitId": {"other": snap("other", "Spark", 12.6), "codex": snap("codex", None, 3)}}
        groups, _ = CodexUsageState().parse(json.dumps(data))
        self.assertEqual([(g["name"], g["meters"][0]["pct"]) for g in groups], [("codex", 3), ("Spark", 13)])

    def test_falls_back_to_single_rate_limits(self):
        data = {"rateLimits": {"primary": {"usedPercent": 40, "windowDurationMins": 300}}}
        groups, _ = CodexUsageState().parse(json.dumps(data))
        self.assertEqual(groups[0]["meters"], [{"label": "5 小時", "pct": 40, "reset": ""}])

    def test_window_label(self):
        self.assertEqual(
            [window_label(m, "?") for m in (300, 10080, 90, None, 0)],
            ["5 小時", "7 天", "90 分鐘", "?", "?"],
        )

    def test_no_limits_raises_without_account_id(self):
        with self.assertRaises(UsageError) as ctx:
            CodexUsageState().parse(json.dumps({"accountId": "secret-id", "rateLimits": None}))
        self.assertNotIn("secret-id", str(ctx.exception))


class CodexContextTest(unittest.TestCase):
    def test_rollout_fixture(self):
        tokens, window, model, busy = codex_context.parse_tail(read("codex-rollout-0.178.0.jsonl"))
        self.assertEqual((tokens, window, model, busy), (17559, 258400, "gpt-6.3-astra", False))

    def test_busy_when_last_state_is_task_started(self):
        lines = read("codex-rollout-0.178.0.jsonl").splitlines()
        text = "\n".join(lines[:3])  # 少了 task_complete
        self.assertTrue(codex_context.parse_tail(text)[3])

    def test_uses_latest_token_count(self):
        def count(total):
            return json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": {
                "last_token_usage": {"total_tokens": total}, "model_context_window": 1000}}})
        self.assertEqual(codex_context.parse_tail("\n".join([count(100), count(300)]))[0], 300)

    def test_no_token_count_or_garbage(self):
        self.assertEqual(codex_context.parse_tail("not json\n[1]\n{}\n"), (None, None, None, False))

    def test_used_percent_matches_status_left(self):
        # /status 實測：17.6k used / 258k → 98% left
        self.assertEqual(100 - codex_context.used_percent(17559, 258400), 98)
        self.assertEqual([codex_context.used_percent(t, 258400) for t in (0, 12000, 258400, 999999)], [0, 0, 100, 100])

    def test_context_info_formats_percent(self):
        path = os.path.join(FIXTURES, "codex-rollout-0.178.0.jsonl")
        original = codex_context.find_rollout
        codex_context.find_rollout = lambda pid: path
        try:
            info = codex_context.context_info(1)
        finally:
            codex_context.find_rollout = original
        self.assertEqual((info["pct"], info["tokens_text"], info["window_text"], info["model_name"]),
                         (2, "18k", "258k", "gpt-6.3-astra"))


if __name__ == "__main__":
    unittest.main()
