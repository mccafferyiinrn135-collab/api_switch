"""Unit / integration tests for apiswitch_core (no network mutation of real configs by default)."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import apiswitch_core as core


class TomlDumpTests(unittest.TestCase):
    def test_roundtrip_nested(self):
        data = {
            "model_provider": "apiswitch",
            "model": "gpt-5",
            "model_providers": {
                "apiswitch": {
                    "name": "API Switch",
                    "base_url": "https://example.com",
                    "wire_api": "responses",
                    "env_key": "OPENAI_API_KEY",
                }
            },
            "projects": {"c:\\users\\x": {"trust_level": "trusted"}},
        }
        text = core._dump_toml(data)
        import tomllib
        parsed = tomllib.loads(text)
        self.assertEqual(parsed["model_provider"], "apiswitch")
        self.assertEqual(parsed["model_providers"]["apiswitch"]["base_url"], "https://example.com")
        self.assertEqual(parsed["projects"]["c:\\users\\x"]["trust_level"], "trusted")

    def test_quoted_keys(self):
        data = {"projects": {"d:\\桌面\\fwq": {"trust_level": "trusted"}}}
        text = core._dump_toml(data)
        import tomllib
        parsed = tomllib.loads(text)
        self.assertIn("d:\\桌面\\fwq", parsed["projects"])


class HelperTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(core.normalize_base_url("https://x.com/"), "https://x.com")
        self.assertEqual(core.normalize_base_url("  https://x.com//  "), "https://x.com")

    def test_codex_base_url_appends_v1(self):
        # bare host -> needs /v1 so codex hits /v1/responses
        self.assertEqual(core.codex_base_url("https://gateway.example.com"), "https://gateway.example.com/v1")
        self.assertEqual(core.codex_base_url("https://gateway.example.com/"), "https://gateway.example.com/v1")
        # already has a path -> left as-is
        self.assertEqual(core.codex_base_url("https://x.com/v1"), "https://x.com/v1")
        self.assertEqual(core.codex_base_url("http://1.2.3.4:3000/api"), "http://1.2.3.4:3000/api")

    def test_versioned_url_does_not_duplicate_v1(self):
        self.assertEqual(core.versioned_url("https://x.com", "models"), "https://x.com/v1/models")
        self.assertEqual(core.versioned_url("https://x.com/v1", "models"), "https://x.com/v1/models")
        self.assertEqual(core.versioned_url("https://x.com/v1/", "/responses"), "https://x.com/v1/responses")

    def test_versioned_url_keeps_custom_path(self):
        self.assertEqual(core.versioned_url("https://x.com/openai", "models"), "https://x.com/openai/v1/models")

    def test_mask(self):
        self.assertEqual(core.mask_key(""), "(empty)")
        self.assertTrue("..." in core.mask_key("demo-key-1234567890abcdef"))

    def test_no_proxy(self):
        hosts = core._no_proxy_hosts("https://www.gateway.example.com")
        self.assertIn("gateway.example.com", hosts)
        self.assertIn("www.gateway.example.com", hosts)
        self.assertIn("localhost", hosts)

    def test_extract_models(self):
        raw = json.dumps({"data": [{"id": "gpt-5.5"}, {"id": "sonnet"}, {"name": "haiku"}]})
        self.assertEqual(core._extract_models(raw), ["gpt-5.5", "sonnet", "haiku"])

    def test_rank_models_prefers_current_tool_family(self):
        models = ["gpt-5.5", "claude-sonnet-4-6", "gemini-3-pro", "claude-opus-4-6"]
        self.assertEqual(core._rank_models("claude", models)[:2], ["claude-opus-4-6", "claude-sonnet-4-6"])
        self.assertEqual(core._rank_models("codex", models)[0], "gpt-5.5")


class ConfigWriteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        # redirect module paths into temp dir
        self._orig = {
            "CLAUDE_DIR": core.CLAUDE_DIR,
            "CLAUDE_SETTINGS": core.CLAUDE_SETTINGS,
            "CLAUDE_LOCAL_SETTINGS": core.CLAUDE_LOCAL_SETTINGS,
            "CODEX_DIR": core.CODEX_DIR,
            "CODEX_CONFIG": core.CODEX_CONFIG,
            "CODEX_AUTH": core.CODEX_AUTH,
            "set_user_env_var": core.set_user_env_var,
        }
        self._orig_env = {
            name: os.environ.get(name)
            for name in (
                "ANTHROPIC_BASE_URL",
                "ANTHROPIC_AUTH_TOKEN",
                "ANTHROPIC_API_KEY",
                "ANTHROPIC_MODEL",
                "OPENAI_API_KEY",
            )
        }
        for name in self._orig_env:
            os.environ.pop(name, None)
        core.CLAUDE_DIR = d / ".claude"
        core.CLAUDE_SETTINGS = core.CLAUDE_DIR / "settings.json"
        core.CLAUDE_LOCAL_SETTINGS = core.CLAUDE_DIR / "settings.local.json"
        core.CODEX_DIR = d / ".codex"
        core.CODEX_CONFIG = core.CODEX_DIR / "config.toml"
        core.CODEX_AUTH = core.CODEX_DIR / "auth.json"
        core.set_user_env_var = self._fake_set_user_env_var

    def _fake_set_user_env_var(self, name, value):
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
        return True

    def tearDown(self):
        for k, v in self._orig.items():
            setattr(core, k, v)
        for name, value in self._orig_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.tmp.cleanup()

    def test_configure_claude(self):
        res = core.configure_claude("https://api.test.com/", "demo-test-key-123", model="claude-opus-4-8")
        cfg = json.loads(Path(res["path"]).read_text(encoding="utf-8"))
        self.assertEqual(cfg["env"]["ANTHROPIC_BASE_URL"], "https://api.test.com")
        self.assertEqual(cfg["env"]["ANTHROPIC_AUTH_TOKEN"], "demo-test-key-123")
        self.assertNotIn("ANTHROPIC_API_KEY", cfg["env"])
        self.assertNotIn("no_proxy", cfg["env"])
        self.assertEqual(cfg["model"], "claude-opus-4-8")
        self.assertEqual(res["auth_mode"], core.CLAUDE_AUTH_TOKEN)
        st = core.read_claude_status()
        self.assertTrue(st["configured"])
        self.assertEqual(st["auth_mode"], core.CLAUDE_AUTH_TOKEN)

    def test_configure_claude_preserves_existing(self):
        core.CLAUDE_DIR.mkdir(parents=True, exist_ok=True)
        core.CLAUDE_SETTINGS.write_text(json.dumps({"customKey": 42, "env": {"FOO": "bar"}}), encoding="utf-8")
        core.configure_claude("https://api.test.com", "demo-x")
        cfg = json.loads(core.CLAUDE_SETTINGS.read_text(encoding="utf-8"))
        self.assertEqual(cfg["customKey"], 42)
        self.assertEqual(cfg["env"]["FOO"], "bar")

    def test_configure_claude_updates_local_override(self):
        core.CLAUDE_DIR.mkdir(parents=True, exist_ok=True)
        core.CLAUDE_SETTINGS.write_text(
            json.dumps({"model": "sonnet", "env": {"ANTHROPIC_BASE_URL": "https://old.example"}}),
            encoding="utf-8",
        )
        core.CLAUDE_LOCAL_SETTINGS.write_text(
            json.dumps({
                "permissions": {"allow": ["Bash(ls *)"]},
                "model": "gpt-5.5",
                "env": {"ANTHROPIC_API_KEY": "old", "no_proxy": "old.local"},
            }),
            encoding="utf-8",
        )

        res = core.configure_claude("https://api.test.com", "demo-x", model="sonnet")
        user_cfg = json.loads(core.CLAUDE_SETTINGS.read_text(encoding="utf-8"))
        local_cfg = json.loads(core.CLAUDE_LOCAL_SETTINGS.read_text(encoding="utf-8"))

        self.assertEqual(user_cfg["model"], "sonnet")
        self.assertEqual(local_cfg["model"], "sonnet")
        self.assertEqual(local_cfg["permissions"]["allow"], ["Bash(ls *)"])
        self.assertEqual(local_cfg["env"]["ANTHROPIC_AUTH_TOKEN"], "demo-x")
        self.assertNotIn("ANTHROPIC_API_KEY", local_cfg["env"])
        self.assertNotIn("no_proxy", local_cfg["env"])
        self.assertEqual(res["local_path"], str(core.CLAUDE_LOCAL_SETTINGS))
        st = core.read_claude_status()
        self.assertEqual(st["model"], "sonnet")
        self.assertEqual(st["auth_mode"], core.CLAUDE_AUTH_TOKEN)

    def test_configure_codex(self):
        # seed existing config with project trust to verify preservation
        core.CODEX_DIR.mkdir(parents=True, exist_ok=True)
        core.CODEX_CONFIG.write_text(
            'model = "old"\n[projects.\'c:\\\\x\']\ntrust_level = "trusted"\n', encoding="utf-8"
        )
        res = core.configure_codex("https://api.test.com/", "demo-codex-key-1", model="gpt-5", wire_api="responses")
        import tomllib
        cfg = tomllib.loads(Path(res["config"]).read_text(encoding="utf-8"))
        self.assertEqual(cfg["model_provider"], "apiswitch")
        self.assertEqual(cfg["model"], "gpt-5")
        self.assertEqual(cfg["model_providers"]["apiswitch"]["base_url"], "https://api.test.com/v1")
        self.assertEqual(cfg["model_providers"]["apiswitch"]["wire_api"], "responses")
        self.assertEqual(cfg["model_providers"]["apiswitch"]["env_key"], "OPENAI_API_KEY")
        self.assertIn("projects", cfg)  # preserved
        auth = json.loads(Path(res["auth"]).read_text(encoding="utf-8"))
        self.assertEqual(auth["OPENAI_API_KEY"], "demo-codex-key-1")
        self.assertEqual(auth["auth_mode"], "apikey")
        st = core.read_codex_status()
        self.assertTrue(st["configured"])

    def test_empty_inputs_raise(self):
        with self.assertRaises(ValueError):
            core.configure_claude("", "x")
        with self.assertRaises(ValueError):
            core.configure_codex("https://x.com", "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
