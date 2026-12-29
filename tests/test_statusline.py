"""Tests for statusline module."""
import json
import pytest
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock
from io import StringIO

# Add src directory to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from statusline import extract_data, main


class TestExtractData:
    """Tests for extract_data function."""

    def test_extract_model_id(self):
        """Test extracts model ID."""
        json_data = {"model": {"id": "claude-sonnet-4"}}
        config = {}
        result = extract_data(json_data, config)
        assert result["model"] == "claude-sonnet-4"

    def test_extract_model_fallback_to_display_name(self):
        """Test falls back to display_name when id not available."""
        json_data = {"model": {"display_name": "Sonnet 4"}}
        config = {}
        result = extract_data(json_data, config)
        assert result["model"] == "Sonnet 4"

    def test_extract_model_appends_effort_level(self):
        """Test shows the reasoning effort next to the model."""
        json_data = {"model": {"id": "claude-opus-5"}, "effort": {"level": "high"}}
        assert extract_data(json_data, {})["model"] == "claude-opus-5 (high)"

    def test_effort_without_model_is_ignored(self):
        """Test effort alone does not create a model field."""
        assert "model" not in extract_data({"effort": {"level": "high"}}, {})

    def test_extract_pr_from_json(self, tmp_path):
        """Test the PR sent by Claude Code is shown after the branch."""
        (tmp_path / ".git").mkdir()
        (tmp_path / ".git" / "HEAD").write_text("ref: refs/heads/feature\n")
        json_data = {
            "workspace": {"current_dir": str(tmp_path)},
            "pr": {"number": 42, "review_state": "approved"},
        }
        git_branch = extract_data(json_data, {})["git_branch"]
        assert git_branch.startswith("feature")
        assert "PR#42" in git_branch

    def test_only_visible_system_fields_are_measured(self):
        """Test hidden system fields are never sampled."""
        config = {"visible_fields": {"cpu_usage": False, "memory_usage": True}}
        with patch("data_extractor.get_cpu_usage") as cpu, \
                patch("data_extractor.get_memory_usage", return_value="8GB"), \
                patch("data_extractor.get_battery_status") as battery:
            result = extract_data({}, config)
        assert result["memory_usage"] == "8GB"
        cpu.assert_not_called()
        battery.assert_not_called()

    def test_visible_cpu_is_measured(self):
        """Test the CPU field still renders when enabled."""
        with patch("data_extractor.get_cpu_usage", return_value="12%"):
            result = extract_data({}, {"visible_fields": {"cpu_usage": True}})
        assert result["cpu_usage"] == "12%"

    def test_extract_version(self):
        """Test extracts version."""
        json_data = {"version": "v1.0.85"}
        config = {}
        result = extract_data(json_data, config)
        assert result["version"] == "v1.0.85"

    def test_extract_context_remaining(self):
        """Test extracts context remaining percentage."""
        json_data = {
            "context_window": {
                "remaining_percentage": 85
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["context_remaining"] == 85

    def test_extract_total_tokens(self):
        """Test calculates total tokens from input and output."""
        json_data = {
            "context_window": {
                "total_input_tokens": 1000,
                "total_output_tokens": 500
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["tokens"] == 1500

    def test_extract_current_dir(self):
        """Test extracts current directory basename."""
        json_data = {
            "workspace": {
                "current_dir": "/path/to/my-project"
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["current_dir"] == "my-project"

    def test_extract_current_dir_root(self):
        """Test handles root directory."""
        json_data = {
            "workspace": {
                "current_dir": "/"
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["current_dir"] == "/"

    def test_extract_git_branch(self, tmp_path):
        """Test extracts git branch."""
        # Create a mock git repo
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        head_file = git_dir / "HEAD"
        head_file.write_text("ref: refs/heads/feature-branch\n")

        json_data = {
            "workspace": {
                "current_dir": str(tmp_path)
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["git_branch"] == "feature-branch"

    def test_extract_git_branch_truncates_long_name(self, tmp_path):
        """Long branch names are truncated using max_branch_length from config."""
        long_branch = "feature/very-long-feature-branch-name-for-testing-statusline-truncation"
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        head_file = git_dir / "HEAD"
        head_file.write_text(f"ref: refs/heads/{long_branch}\n")

        json_data = {"workspace": {"current_dir": str(tmp_path)}}
        config = {"max_branch_length": 20}
        result = extract_data(json_data, config)
        # First field of git_branch (split by space) is the branch name
        rendered_branch = result["git_branch"].split(" ")[0]
        assert len(rendered_branch) == 20
        assert rendered_branch.endswith("…")
        assert rendered_branch == long_branch[:19] + "…"

    def test_extract_git_branch_truncation_disabled_with_zero(self, tmp_path):
        """Setting max_branch_length to 0 disables truncation."""
        long_branch = "feature/" + "x" * 100
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        head_file = git_dir / "HEAD"
        head_file.write_text(f"ref: refs/heads/{long_branch}\n")

        json_data = {"workspace": {"current_dir": str(tmp_path)}}
        config = {"max_branch_length": 0}
        result = extract_data(json_data, config)
        rendered_branch = result["git_branch"].split(" ")[0]
        assert rendered_branch == long_branch

    def test_extract_git_branch_default_truncation(self, tmp_path):
        """When config omits max_branch_length, the default (40) is applied."""
        long_branch = "feature/" + "x" * 100
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        head_file = git_dir / "HEAD"
        head_file.write_text(f"ref: refs/heads/{long_branch}\n")

        json_data = {"workspace": {"current_dir": str(tmp_path)}}
        config = {}  # missing key -> default 40
        result = extract_data(json_data, config)
        rendered_branch = result["git_branch"].split(" ")[0]
        assert len(rendered_branch) == 40
        assert rendered_branch.endswith("…")

    def test_extract_cost(self):
        """Test extracts cost."""
        json_data = {
            "cost": {
                "total_cost_usd": 2.48
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["cost"] == 2.48

    def test_extract_duration(self):
        """Test extracts duration."""
        json_data = {
            "cost": {
                "total_duration_ms": 120000
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["duration"] == 120000

    def test_calculate_cost_per_hour(self):
        """Test calculates cost per hour."""
        json_data = {
            "cost": {
                "total_cost_usd": 1.0,
                "total_duration_ms": 3600000  # 1 hour
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["cost_per_hour"] == 1.0

    def test_calculate_tokens_per_minute(self):
        """Test calculates tokens per minute."""
        json_data = {
            "context_window": {
                "total_input_tokens": 1000,
                "total_output_tokens": 500
            },
            "cost": {
                "total_duration_ms": 60000  # 1 minute
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["tokens_per_minute"] == 1500

    def test_extract_lines_changed(self):
        """Test calculates total lines changed."""
        json_data = {
            "cost": {
                "total_lines_added": 100,
                "total_lines_removed": 50
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["lines_changed"] == 150

    def test_extract_output_style(self):
        """Test extracts output style name."""
        json_data = {
            "output_style": {
                "name": "markdown"
            }
        }
        config = {}
        result = extract_data(json_data, config)
        assert result["output_style"] == "markdown"

    def test_extract_empty_data(self):
        """Test handles empty JSON gracefully and extracts system fields."""
        json_data = {}
        config = {}
        result = extract_data(json_data, config)
        assert isinstance(result, dict)
        # System fields (CPU, memory, battery, python_version, datetime) are always extracted
        # even with empty JSON input since they don't depend on Claude's JSON data
        assert "python_version" in result
        assert "datetime" in result
        # Optional system fields may be present depending on platform
        for field in ["cpu_usage", "memory_usage", "battery"]:
            if field in result:
                assert isinstance(result[field], str)


class TestMain:
    """Tests for main function."""

    def test_main_with_valid_input(self, monkeypatch, tmp_path):
        """Test main function with valid input."""
        monkeypatch.delenv("NO_COLOR", raising=False)

        # Mock stdin with valid JSON
        test_input = json.dumps({
            "model": {"id": "claude-sonnet-4"},
            "version": "v1.0.0",
            "workspace": {"current_dir": str(tmp_path)}
        })

        # Mock config location
        test_config_dir = tmp_path / "config"
        test_config_file = test_config_dir / "config.json"
        monkeypatch.setattr("config_manager.CONFIG_DIR", test_config_dir)
        monkeypatch.setattr("config_manager.CONFIG_FILE", test_config_file)

        with patch('sys.stdin', StringIO(test_input)):
            with patch('sys.stdout', new=StringIO()) as mock_stdout:
                main()
                output = mock_stdout.getvalue()
                assert len(output) > 0

    def test_main_with_invalid_json(self, monkeypatch, capsys):
        """Test main function handles invalid JSON."""
        with patch('sys.stdin', StringIO("invalid json")):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 1

    def test_main_with_colors_disabled_in_config(self, monkeypatch, tmp_path):
        """Test main function respects enable_colors config."""
        monkeypatch.delenv("NO_COLOR", raising=False)

        test_input = json.dumps({
            "model": {"id": "claude-sonnet-4"}
        })

        # Create config with colors disabled
        test_config_dir = tmp_path / "config"
        test_config_dir.mkdir()
        test_config_file = test_config_dir / "config.json"

        from config_manager import get_default_config
        config = get_default_config()
        config["enable_colors"] = False

        with open(test_config_file, 'w') as f:
            json.dump(config, f)

        monkeypatch.setattr("config_manager.CONFIG_DIR", test_config_dir)
        monkeypatch.setattr("config_manager.CONFIG_FILE", test_config_file)

        with patch('sys.stdin', StringIO(test_input)):
            with patch('sys.stdout', new=StringIO()) as mock_stdout:
                main()
                output = mock_stdout.getvalue()
                # Output should not contain ANSI codes
                assert "\033[" not in output

    def test_main_with_no_color_env(self, monkeypatch, tmp_path):
        """Test main function respects NO_COLOR environment variable."""
        monkeypatch.setenv("NO_COLOR", "1")

        test_input = json.dumps({
            "model": {"id": "claude-sonnet-4"}
        })

        test_config_dir = tmp_path / "config"
        test_config_file = test_config_dir / "config.json"
        monkeypatch.setattr("config_manager.CONFIG_DIR", test_config_dir)
        monkeypatch.setattr("config_manager.CONFIG_FILE", test_config_file)

        with patch('sys.stdin', StringIO(test_input)):
            with patch('sys.stdout', new=StringIO()) as mock_stdout:
                main()
                output = mock_stdout.getvalue()
                # Output should not contain ANSI codes
                assert "\033[" not in output

    def test_main_compact_mode(self, monkeypatch, tmp_path):
        """Test main function uses compact mode by default."""
        monkeypatch.delenv("NO_COLOR", raising=False)

        test_input = json.dumps({
            "model": {"id": "claude-sonnet-4"},
            "version": "v1.0.0"
        })

        test_config_dir = tmp_path / "config"
        test_config_file = test_config_dir / "config.json"
        monkeypatch.setattr("config_manager.CONFIG_DIR", test_config_dir)
        monkeypatch.setattr("config_manager.CONFIG_FILE", test_config_file)

        with patch('sys.stdin', StringIO(test_input)):
            with patch('sys.stdout', new=StringIO()) as mock_stdout:
                main()
                output = mock_stdout.getvalue()
                # Compact mode shouldn't have labels like "Model:"
                assert "Model:" not in output

    def test_main_verbose_mode(self, monkeypatch, tmp_path):
        """Test main function uses verbose mode when configured."""
        monkeypatch.delenv("NO_COLOR", raising=False)

        test_input = json.dumps({
            "model": {"id": "claude-sonnet-4"},
            "version": "v1.0.0"
        })

        # Create config with verbose mode
        test_config_dir = tmp_path / "config"
        test_config_dir.mkdir()
        test_config_file = test_config_dir / "config.json"

        from config_manager import get_default_config
        config = get_default_config()
        config["display_mode"] = "verbose"

        with open(test_config_file, 'w') as f:
            json.dump(config, f)

        monkeypatch.setattr("config_manager.CONFIG_DIR", test_config_dir)
        monkeypatch.setattr("config_manager.CONFIG_FILE", test_config_file)

        with patch('sys.stdin', StringIO(test_input)):
            with patch('sys.stdout', new=StringIO()) as mock_stdout:
                main()
                output = mock_stdout.getvalue()
                # Verbose mode should have labels
                assert "Model:" in output
