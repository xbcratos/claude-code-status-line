"""Tests for git_utils module."""
import subprocess
import pytest
import sys
from pathlib import Path
from unittest.mock import Mock, patch, mock_open

# Add src directory to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from git_utils import (
    get_git_branch,
    get_git_status,
    _is_git_dirty,
    _get_ahead_behind,
    format_pr_status,
    truncate_branch_name,
)
from colors import colorize
import constants


class TestGetGitBranch:
    """Tests for get_git_branch function."""

    def test_get_branch_from_git_head_file(self, tmp_path):
        """Test reading branch from .git/HEAD file."""
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        head_file = git_dir / "HEAD"
        head_file.write_text("ref: refs/heads/main\n")

        result = get_git_branch(str(tmp_path))
        assert result == "main"

    def test_get_branch_from_git_head_feature_branch(self, tmp_path):
        """Test reading feature branch from .git/HEAD."""
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        head_file = git_dir / "HEAD"
        head_file.write_text("ref: refs/heads/feature/awesome-feature\n")

        result = get_git_branch(str(tmp_path))
        assert result == "feature/awesome-feature"

    def test_detached_head_state(self, tmp_path):
        """Test handling detached HEAD (returns short commit hash)."""
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        head_file = git_dir / "HEAD"
        head_file.write_text("abc123def456789\n")

        result = get_git_branch(str(tmp_path))
        assert result == "abc123d"  # First 7 chars

    def test_git_worktree(self, tmp_path):
        """Test handling git worktrees where .git is a file."""
        git_file = tmp_path / ".git"
        actual_git_dir = tmp_path / "actual-git"
        actual_git_dir.mkdir()
        head_file = actual_git_dir / "HEAD"
        head_file.write_text("ref: refs/heads/worktree-branch\n")

        git_file.write_text(f"gitdir: {actual_git_dir}\n")

        result = get_git_branch(str(tmp_path))
        assert result == "worktree-branch"

    def test_no_git_repository(self, tmp_path):
        """Test returns empty string when not in a git repo."""
        result = get_git_branch(str(tmp_path))
        assert result == ""

    def test_fallback_to_git_command(self, tmp_path, monkeypatch):
        """Test falls back to git command when HEAD file doesn't exist."""
        # Create .git dir but no HEAD file
        git_dir = tmp_path / ".git"
        git_dir.mkdir()

        # Mock subprocess to return a branch name
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = "command-branch\n"

        with patch('subprocess.run', return_value=mock_result) as mock_run:
            result = get_git_branch(str(tmp_path))
            assert result == "command-branch"
            mock_run.assert_called_once()

    def test_git_command_failure(self, tmp_path):
        """Test handles git command failure gracefully."""
        with patch('subprocess.run', side_effect=subprocess.SubprocessError):
            result = get_git_branch(str(tmp_path))
            assert result == ""

    def test_git_command_timeout(self, tmp_path):
        """Test handles git command timeout."""
        with patch('subprocess.run', side_effect=subprocess.TimeoutExpired('git', 2)):
            result = get_git_branch(str(tmp_path))
            assert result == ""

    def test_git_not_installed(self, tmp_path):
        """Test handles missing git binary."""
        with patch('subprocess.run', side_effect=FileNotFoundError):
            result = get_git_branch(str(tmp_path))
            assert result == ""

    def test_ioerror_reading_head_file(self, tmp_path):
        """Test handles IO errors when reading HEAD file."""
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        head_file = git_dir / "HEAD"
        head_file.write_text("ref: refs/heads/main\n")

        # Make file unreadable
        with patch('builtins.open', side_effect=IOError("Permission denied")):
            # Should fall back to git command
            with patch('subprocess.run') as mock_run:
                mock_run.return_value.returncode = 1
                result = get_git_branch(str(tmp_path))
                assert result == ""


class TestIsGitDirty:
    """Tests for _is_git_dirty function."""

    def test_clean_repository(self, tmp_path):
        """Test returns False for clean repository."""
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = ""

        with patch('subprocess.run', return_value=mock_result):
            result = _is_git_dirty(str(tmp_path))
            assert result is False

    def test_dirty_repository_with_changes(self, tmp_path):
        """Test returns True when there are uncommitted changes."""
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = " M src/file.py\n"

        with patch('subprocess.run', return_value=mock_result):
            result = _is_git_dirty(str(tmp_path))
            assert result is True

    def test_dirty_repository_with_untracked_files(self, tmp_path):
        """Test returns True for untracked files."""
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = "?? newfile.py\n"

        with patch('subprocess.run', return_value=mock_result):
            result = _is_git_dirty(str(tmp_path))
            assert result is True

    def test_git_command_failure(self, tmp_path):
        """Test returns None when git command fails."""
        mock_result = Mock()
        mock_result.returncode = 128

        with patch('subprocess.run', return_value=mock_result):
            result = _is_git_dirty(str(tmp_path))
            assert result is None

    def test_git_not_installed(self, tmp_path):
        """Test returns None when git is not installed."""
        with patch('subprocess.run', side_effect=FileNotFoundError):
            result = _is_git_dirty(str(tmp_path))
            assert result is None

    def test_subprocess_error(self, tmp_path):
        """Test returns None on subprocess error."""
        with patch('subprocess.run', side_effect=subprocess.SubprocessError):
            result = _is_git_dirty(str(tmp_path))
            assert result is None


class TestGetAheadBehind:
    """Tests for _get_ahead_behind function."""

    def test_up_to_date_with_remote(self, tmp_path):
        """Test returns (0, 0) when up-to-date with remote."""
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = "0\t0\n"

        with patch('subprocess.run', return_value=mock_result):
            ahead, behind = _get_ahead_behind(str(tmp_path))
            assert ahead == 0
            assert behind == 0

    def test_ahead_of_remote(self, tmp_path):
        """Test returns correct count when ahead of remote."""
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = "3\t0\n"

        with patch('subprocess.run', return_value=mock_result):
            ahead, behind = _get_ahead_behind(str(tmp_path))
            assert ahead == 3
            assert behind == 0

    def test_behind_remote(self, tmp_path):
        """Test returns correct count when behind remote."""
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = "0\t5\n"

        with patch('subprocess.run', return_value=mock_result):
            ahead, behind = _get_ahead_behind(str(tmp_path))
            assert ahead == 0
            assert behind == 5

    def test_both_ahead_and_behind(self, tmp_path):
        """Test returns correct counts when both ahead and behind."""
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = "2\t3\n"

        with patch('subprocess.run', return_value=mock_result):
            ahead, behind = _get_ahead_behind(str(tmp_path))
            assert ahead == 2
            assert behind == 3

    def test_no_upstream_branch(self, tmp_path):
        """Test returns (0, 0) when no upstream branch is configured."""
        mock_result = Mock()
        mock_result.returncode = 128
        mock_result.stdout = ""

        with patch('subprocess.run', return_value=mock_result):
            ahead, behind = _get_ahead_behind(str(tmp_path))
            assert ahead == 0
            assert behind == 0

    def test_git_command_failure(self, tmp_path):
        """Test returns (0, 0) on git command failure."""
        with patch('subprocess.run', side_effect=subprocess.SubprocessError):
            ahead, behind = _get_ahead_behind(str(tmp_path))
            assert ahead == 0
            assert behind == 0

    def test_invalid_output_format(self, tmp_path):
        """Test returns (0, 0) when output format is unexpected."""
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = "invalid\n"

        with patch('subprocess.run', return_value=mock_result):
            ahead, behind = _get_ahead_behind(str(tmp_path))
            assert ahead == 0
            assert behind == 0

    def test_non_integer_values(self, tmp_path):
        """Test returns (0, 0) when output contains non-integer values."""
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stdout = "abc\tdef\n"

        with patch('subprocess.run', return_value=mock_result):
            ahead, behind = _get_ahead_behind(str(tmp_path))
            assert ahead == 0
            assert behind == 0


class TestGetGitStatus:
    """Tests for get_git_status function."""

    def test_clean_and_up_to_date(self, tmp_path):
        """Test shows checkmark for clean, up-to-date repository."""
        # Mock git rev-parse (check if in git repo)
        mock_rev_parse = Mock()
        mock_rev_parse.returncode = 0

        # Mock git status --porcelain (clean)
        mock_status = Mock()
        mock_status.returncode = 0
        mock_status.stdout = ""

        # Mock git rev-list (up-to-date)
        mock_rev_list = Mock()
        mock_rev_list.returncode = 0
        mock_rev_list.stdout = "0\t0\n"

        with patch('subprocess.run', side_effect=[mock_rev_parse, mock_status, mock_rev_list]):
            result = get_git_status(str(tmp_path))
            expected = colorize("✓", constants.COLOR_GREEN)
            assert result == expected

    def test_dirty_repository(self, tmp_path):
        """Test shows star for dirty repository."""
        mock_rev_parse = Mock()
        mock_rev_parse.returncode = 0

        mock_status = Mock()
        mock_status.returncode = 0
        mock_status.stdout = " M file.py\n"

        mock_rev_list = Mock()
        mock_rev_list.returncode = 0
        mock_rev_list.stdout = "0\t0\n"

        with patch('subprocess.run', side_effect=[mock_rev_parse, mock_status, mock_rev_list]):
            result = get_git_status(str(tmp_path))
            expected = colorize("★", constants.COLOR_YELLOW)
            assert result == expected

    def test_ahead_of_remote(self, tmp_path):
        """Test shows ahead indicator."""
        mock_rev_parse = Mock()
        mock_rev_parse.returncode = 0

        mock_status = Mock()
        mock_status.returncode = 0
        mock_status.stdout = ""

        mock_rev_list = Mock()
        mock_rev_list.returncode = 0
        mock_rev_list.stdout = "2\t0\n"

        with patch('subprocess.run', side_effect=[mock_rev_parse, mock_status, mock_rev_list]):
            result = get_git_status(str(tmp_path))
            expected = f"{colorize('✓', constants.COLOR_GREEN)} {colorize('↑2', constants.COLOR_CYAN)}"
            assert result == expected

    def test_behind_remote(self, tmp_path):
        """Test shows behind indicator."""
        mock_rev_parse = Mock()
        mock_rev_parse.returncode = 0

        mock_status = Mock()
        mock_status.returncode = 0
        mock_status.stdout = ""

        mock_rev_list = Mock()
        mock_rev_list.returncode = 0
        mock_rev_list.stdout = "0\t3\n"

        with patch('subprocess.run', side_effect=[mock_rev_parse, mock_status, mock_rev_list]):
            result = get_git_status(str(tmp_path))
            expected = f"{colorize('✓', constants.COLOR_GREEN)} {colorize('↓3', constants.COLOR_MAGENTA)}"
            assert result == expected

    def test_dirty_ahead_and_behind(self, tmp_path):
        """Test shows all indicators when dirty, ahead, and behind."""
        mock_rev_parse = Mock()
        mock_rev_parse.returncode = 0

        mock_status = Mock()
        mock_status.returncode = 0
        mock_status.stdout = "?? newfile.py\n"

        mock_rev_list = Mock()
        mock_rev_list.returncode = 0
        mock_rev_list.stdout = "1\t2\n"

        with patch('subprocess.run', side_effect=[mock_rev_parse, mock_status, mock_rev_list]):
            result = get_git_status(str(tmp_path))
            expected = f"{colorize('★', constants.COLOR_YELLOW)} {colorize('↓2', constants.COLOR_MAGENTA)} {colorize('↑1', constants.COLOR_CYAN)}"
            assert result == expected

    def test_not_in_git_repository(self, tmp_path):
        """Test returns empty string when not in git repository."""
        mock_result = Mock()
        mock_result.returncode = 128

        with patch('subprocess.run', return_value=mock_result):
            result = get_git_status(str(tmp_path))
            assert result == ""

    def test_git_command_error(self, tmp_path):
        """Test returns empty string on git command error."""
        with patch('subprocess.run', side_effect=subprocess.SubprocessError):
            result = get_git_status(str(tmp_path))
            assert result == ""

    def test_git_not_installed(self, tmp_path):
        """Test returns empty string when git is not installed."""
        with patch('subprocess.run', side_effect=FileNotFoundError):
            result = get_git_status(str(tmp_path))
            assert result == ""


class TestFormatPRStatus:
    """Tests for format_pr_status function."""

    @pytest.mark.parametrize("review_state, color", [
        ("approved", constants.COLOR_GREEN),
        ("pending", constants.COLOR_GREEN),
        ("draft", constants.COLOR_YELLOW),
        ("changes_requested", constants.COLOR_RED),
    ])
    def test_review_state_sets_color(self, review_state, color, monkeypatch):
        """Each review state maps to its color."""
        monkeypatch.delenv("NO_COLOR", raising=False)
        result = format_pr_status({"number": 123, "review_state": review_state})
        assert result == colorize("PR#123", color)
        assert "\033[" in result

    def test_missing_review_state_shows_green(self):
        """Claude Code can send a PR without a review state."""
        assert format_pr_status({"number": 7}) == colorize("PR#7", constants.COLOR_GREEN)

    def test_no_pull_request_returns_empty(self):
        """No PR data means no PR text."""
        assert format_pr_status({}) == ""


class TestTruncateBranchName:
    """Tests for truncate_branch_name helper."""

    def test_short_branch_unchanged(self):
        """Branches at or below the limit are returned as-is."""
        assert truncate_branch_name("main", 40) == "main"
        assert truncate_branch_name("a" * 40, 40) == "a" * 40

    def test_long_branch_truncated_with_ellipsis(self):
        """Branches over the limit are truncated and end with the ellipsis."""
        long_branch = "feature/very-long-feature-branch-name-for-testing"
        result = truncate_branch_name(long_branch, 20)
        assert len(result) == 20
        assert result.endswith(constants.BRANCH_TRUNCATION_ELLIPSIS)
        assert result == long_branch[:19] + constants.BRANCH_TRUNCATION_ELLIPSIS

    def test_zero_disables_truncation(self):
        """A max length of 0 disables truncation entirely."""
        long_branch = "x" * 200
        assert truncate_branch_name(long_branch, 0) == long_branch

    def test_negative_disables_truncation(self):
        """A negative max length disables truncation entirely."""
        long_branch = "x" * 200
        assert truncate_branch_name(long_branch, -5) == long_branch

    def test_max_length_one_returns_only_ellipsis(self):
        """A max length of 1 collapses any over-limit branch to the ellipsis."""
        assert truncate_branch_name("main", 1) == constants.BRANCH_TRUNCATION_ELLIPSIS

    def test_empty_branch_unchanged(self):
        """An empty branch name returns empty regardless of the limit."""
        assert truncate_branch_name("", 10) == ""
        assert truncate_branch_name("", 0) == ""
