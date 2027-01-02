"""Tests for scripts/sanitize_n8n_workflow.py.

Fake secrets are assembled at runtime so that no secret-shaped literal exists in the repo
(and gitleaks stays quiet).
"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("sanitize", ROOT / "scripts" / "sanitize_n8n_workflow.py")
sanitize = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sanitize)


def fake_bot_token() -> str:
    return "1" * 9 + ":" + "A" * 35


def clean_workflow() -> dict:
    return {
        "name": "meals-intake",
        "nodes": [
            {
                "name": "Telegram Trigger",
                "type": "n8n-nodes-base.telegramTrigger",
                "typeVersion": 1.1,
                "position": [1200000, 300],  # layout numbers must not be flagged
                "parameters": {"additionalFields": {"userIds": "REPLACE_WITH_TELEGRAM_USER_ID"}},
                "credentials": {"telegramApi": {"name": "Meals bot"}},
            }
        ],
        "connections": {},
        "settings": {"timezone": "Europe/Warsaw"},
    }


def dirty_workflow() -> dict:
    wf = clean_workflow()
    wf["pinData"] = {"Telegram Trigger": [{"json": {"text": "real meal"}}]}
    wf["meta"] = {"instanceId": "abc"}
    wf["id"] = "wf123"
    wf["versionId"] = "v1"
    wf["settings"]["errorWorkflow"] = "wf456"
    wf["settings"]["callerIds"] = "wf789"
    wf["nodes"][0]["id"] = "3f2a9c1e-1111-4222-8333-944455556666"
    wf["nodes"][0]["webhookId"] = "hook-1"
    wf["nodes"][0]["parameters"]["additionalFields"]["userIds"] = "98765432"
    wf["nodes"][0]["credentials"]["telegramApi"]["id"] = "cred-7"
    return wf


class SanitizeTests(unittest.TestCase):
    def test_removes_private_fields(self):
        clean = sanitize.sanitize(dirty_workflow())
        self.assertEqual(clean, clean_workflow())

    def test_clean_workflow_has_no_findings(self):
        self.assertEqual(sanitize.find_secrets(clean_workflow()), [])

    def test_detects_secrets(self):
        cases = {
            "telegram bot token": fake_bot_token(),
            "anthropic api key": "sk-" + "ant-" + "x" * 30,
            "password assignment": "Server=s;Pass" + "word=hunter2xyz;",
            "e-mail address": "someone" + "@" + "example.com",
            "ipv4 address": "203.0.113." + "7",
            "long numeric id (chat/user id?)": "chat " + "98765432",
        }
        for kind, value in cases.items():
            with self.subTest(kind=kind):
                wf = clean_workflow()
                wf["nodes"][0]["parameters"]["text"] = value
                kinds = {k for _, k in sanitize.find_secrets(wf)}
                self.assertIn(kind, kinds)

    def test_detects_numeric_chat_id_value(self):
        wf = clean_workflow()
        wf["nodes"][0]["parameters"]["chatId"] = 123456789
        self.assertTrue(sanitize.find_secrets(wf))

    def test_masks_every_telegram_trigger_restriction(self):
        for value in ("98765432", "98765432, 87654321", 98765432, "={{ 98765432 }}"):
            with self.subTest(value=value):
                wf = clean_workflow()
                wf["nodes"][0]["parameters"]["additionalFields"] = {"userIds": value, "chatIds": value}
                clean = sanitize.sanitize(wf)
                self.assertEqual(
                    clean["nodes"][0]["parameters"]["additionalFields"],
                    {"userIds": "REPLACE_WITH_TELEGRAM_USER_ID", "chatIds": "REPLACE_WITH_TELEGRAM_CHAT_ID"},
                )
                self.assertEqual(sanitize.find_secrets(clean), [])

    def test_hardcoded_chat_id_in_other_nodes_is_still_rejected(self):
        wf = clean_workflow()
        wf["nodes"].append({"name": "Reply", "type": "n8n-nodes-base.telegram",
                            "parameters": {"chatId": "98765432"}})
        self.assertTrue(sanitize.find_secrets(sanitize.sanitize(wf)))

    def test_check_mode_fails_on_unsanitized_and_never_prints_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wf.json"
            wf = dirty_workflow()
            wf["nodes"][0]["parameters"]["text"] = fake_bot_token()
            path.write_text(json.dumps(wf), encoding="utf-8")
            import contextlib, io
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = sanitize.main(["--check", str(path)])
            self.assertEqual(code, 1)
            self.assertIn("NOT SANITIZED", err.getvalue())
            self.assertNotIn(fake_bot_token(), err.getvalue())
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), wf)  # unchanged

    def test_output_mode_writes_clean_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "raw.json", Path(tmp) / "out" / "wf.json"
            src.write_text(json.dumps(dirty_workflow()), encoding="utf-8")
            self.assertEqual(sanitize.main([str(src), "-o", str(dst)]), 0)
            self.assertEqual(json.loads(dst.read_text(encoding="utf-8")), clean_workflow())
            self.assertEqual(sanitize.main(["--check", str(dst)]), 0)

    def test_output_mode_refuses_to_write_when_secret_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "raw.json", Path(tmp) / "wf.json"
            wf = clean_workflow()
            wf["nodes"][0]["parameters"]["text"] = fake_bot_token()
            src.write_text(json.dumps(wf), encoding="utf-8")
            import contextlib, io
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(sanitize.main([str(src), "-o", str(dst)]), 1)
            self.assertFalse(dst.exists())


if __name__ == "__main__":
    unittest.main()
