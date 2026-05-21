import os

from src.common.config import Config


class TestConfig:
    def test_load_config(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text('{"app": {"name": "test", "port": 8080}}')
        config = Config(str(config_file))
        assert config.get("app.name") == "test"
        assert config.get("app.port") == 8080

    def test_default_value(self):
        config = Config()
        assert config.get("nonexistent.key", "default") == "default"

    def test_set_value(self):
        config = Config()
        config.set("database.host", "localhost")
        assert config.get("database.host") == "localhost"

    def test_nested_set(self):
        config = Config()
        config.set("a.b.c.d", "value")
        assert config.get("a.b.c.d") == "value"

    def test_to_dict(self):
        config = Config()
        config.set("key1", "value1")
        config.set("key2", "value2")
        data = config.to_dict()
        assert data["key1"] == "value1"
        assert data["key2"] == "value2"

    # ── Regression tests for #1402 ──

    def test_documented_legacy_overrides_are_imported(self, monkeypatch):
        """AO_API_URL and AO_API_KEY should be mapped to config paths."""
        monkeypatch.setenv("AO_API_URL", "https://api.example.test")
        monkeypatch.setenv("AO_API_KEY", "sk-test-key-123")

        config = Config()

        assert config.get("api.url") == "https://api.example.test"
        assert config.get("api.key") == "sk-test-key-123"

    def test_runtime_only_values_are_ignored(self, monkeypatch):
        """AO_AGENT_ID and AO_WORKFLOW_ID must not leak into config."""
        monkeypatch.setenv("AO_AGENT_ID", "agent-runtime-42")
        monkeypatch.setenv("AO_WORKFLOW_ID", "wf-runtime-7")
        monkeypatch.setenv("AO_API_URL", "https://api.example.test")

        config = Config()

        assert config.get("agent.id") is None
        assert config.get("workflow.id") is None
        assert config.get("api.url") == "https://api.example.test"

    def test_scoped_config_prefix_overrides(self, monkeypatch):
        """AO_CONFIG_* should populate arbitrary config paths."""
        monkeypatch.setenv("AO_CONFIG_DATABASE_HOST", "db.internal")
        monkeypatch.setenv("AO_CONFIG_DATABASE_PORT", "5432")
        monkeypatch.setenv("AO_CONFIG_LOG_LEVEL", "debug")

        config = Config()

        assert config.get("database.host") == "db.internal"
        assert config.get("database.port") == "5432"
        assert config.get("log.level") == "debug"

    def test_combined_legacy_and_scoped_overrides(self, monkeypatch):
        """Legacy and scoped overrides should coexist and not conflict."""
        monkeypatch.setenv("AO_API_URL", "https://api.example.test")
        monkeypatch.setenv("AO_API_KEY", "sk-legacy-key")
        monkeypatch.setenv("AO_CONFIG_REDIS_URL", "redis://cache:6379")
        monkeypatch.setenv("AO_AGENT_ID", "runtime-agent-1")

        config = Config()

        assert config.get("api.url") == "https://api.example.test"
        assert config.get("api.key") == "sk-legacy-key"
        assert config.get("redis.url") == "redis://cache:6379"
        assert config.get("agent.id") is None

    def test_empty_scoped_prefix_is_skipped(self, monkeypatch):
        """AO_CONFIG_ with nothing after the prefix should be ignored."""
        monkeypatch.setenv("AO_CONFIG_", "trailing-separator-value")

        config = Config()

        # Should not create an empty key at the root
        assert config.to_dict() == {}

    def test_scoped_prefix_values_override_json_config(self, tmp_path, monkeypatch):
        """Environment overrides should take precedence over JSON config."""
        config_file = tmp_path / "config.json"
        config_file.write_text('{"database": {"host": "file-host"}}')

        monkeypatch.setenv("AO_CONFIG_DATABASE_HOST", "env-host")

        config = Config(str(config_file))

        assert config.get("database.host") == "env-host"

    def test_no_leakage_from_other_ao_prefixed_variables(self, monkeypatch):
        """Any AO_* variable not explicitly allowed must be ignored."""
        monkeypatch.setenv("AO_AGENT_ID", "agent-1")
        monkeypatch.setenv("AO_WORKFLOW_ID", "wf-1")
        monkeypatch.setenv("AO_RUNTIME_ID", "rt-1")
        monkeypatch.setenv("AO_SESSION_ID", "sess-1")
        monkeypatch.setenv("AO_TRACE_ID", "trace-1")
        monkeypatch.setenv("AO_TENANT_ID", "tenant-1")
        monkeypatch.setenv("AO_DEPLOYMENT_ID", "deploy-1")

        config = Config()

        # None of these should appear in the config
        data = config.to_dict()
        assert "agent" not in data
        assert "workflow" not in data
        assert "runtime" not in data
        assert "session" not in data
        assert "trace" not in data
        assert "tenant" not in data
        assert "deployment" not in data
