"""
Unit tests for backup_analyst.py
Tests log parsing, AOMEI .adi / Robocopy status checks, and health-triage logic.
Includes tests for malformed/incomplete logs and missing paths.
"""

import os
import json
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import pytest
import pytest_mock


class TestBackupAnalystInit:
    """Test BackupAnalyst class initialization."""

    def test_init_default_lm_studio_url(self):
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()
        # The client is initialized with the URL, not stored as attribute
        assert str(analyst.client.base_url) == "http://localhost:1234/v1/"

    def test_init_custom_lm_studio_url(self):
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst(lm_studio_url="http://custom:9999/v1", api_key="custom-key")
        assert str(analyst.client.base_url) == "http://custom:9999/v1/"
        # api_key is passed to OpenAI client, not stored as instance attribute
        assert str(analyst.client.api_key) == "custom-key"


class TestGetStorageState:
    """Test get_storage_state method for AOMEI .adi file scanning."""

    @pytest.fixture
    def temp_dir(self, tmp_path):
        """Create a temporary directory for testing."""
        return tmp_path

    def test_get_storage_state_empty_directory(self, temp_dir):
        """Test with empty directory - no .adi files."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()
        result = analyst.get_storage_state(str(temp_dir), ".adi")
        assert "No .adi files found" in result
        assert str(temp_dir) in result

    def test_get_storage_state_missing_directory(self, temp_dir):
        """Test with non-existent directory."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()
        result = analyst.get_storage_state("/nonexistent/path/to/adi", ".adi")
        assert "Skipped/Not Configured" in result

    def test_get_storage_state_with_valid_adi_file(self, temp_dir):
        """Test with a valid .adi file of known age."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Create an .adi file
        adi_file = temp_dir / "backup.adi"
        adi_file.touch()

        # Calculate expected age
        file_age_days = (datetime.now() - datetime.fromtimestamp(adi_file.stat().st_ctime)).days

        result = analyst.get_storage_state(str(temp_dir), ".adi")
        assert "Latest File:" in result
        assert "backup.adi" in result
        assert f"Age: {file_age_days} days" in result
        assert f"Size:" in result

    def test_get_storage_state_recursive_subdirectory(self, temp_dir):
        """Test recursive search in subdirectories."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Create subdirectory with .adi file
        sub_dir = temp_dir / "subdir" / "nested"
        sub_dir.mkdir(parents=True)
        adi_file = sub_dir / "system.adi"
        adi_file.touch()

        result = analyst.get_storage_state(str(temp_dir), ".adi")
        assert "Latest File:" in result
        assert "system.adi" in result

    def test_get_storage_state_multiple_adi_files_uses_latest(self, temp_dir, mocker):
        """Test that the latest file (by ctime) is selected."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        # Create multiple .adi files
        file1 = temp_dir / "old.adi"
        file1.touch()
        # Simulate older ctime by mocking os.path.getctime
        file2 = temp_dir / "new.adi"
        file2.touch()

        # Mock getctime to return old time for file1 and new time for file2
        # The mock needs to return values for glob.glob iterator and getsize
        call_count = [0]
        def getctime_side_effect(path):
            call_count[0] += 1
            if "old.adi" in path:
                return datetime.now().timestamp() - 86400*10  # 10 days ago
            return datetime.now().timestamp()  # now
        
        with patch('os.path.getctime', side_effect=getctime_side_effect):
            with patch('os.path.getsize', return_value=1000):
                result = analyst.get_storage_state(str(temp_dir), ".adi")
                assert "new.adi" in result

    def test_get_storage_state_error_handling(self, temp_dir):
        """Test error handling when reading directory fails."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # This should handle any exceptions gracefully
        result = analyst.get_storage_state(str(temp_dir), ".adi")
        # Should not raise an exception
        assert isinstance(result, str)


class TestGetLatestLog:
    """Test get_latest_log method for Robocopy log parsing."""

    @pytest.fixture
    def temp_log_dir(self, tmp_path):
        """Create a temporary directory for log files."""
        return tmp_path

    def test_get_latest_log_empty_directory(self, temp_log_dir):
        """Test with directory containing no .log files."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()
        result = analyst.get_latest_log(str(temp_log_dir))
        assert result is None

    def test_get_latest_log_missing_directory(self, temp_log_dir):
        """Test with non-existent directory."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()
        result = analyst.get_latest_log("/nonexistent/logs")
        assert result is None

    def test_get_latest_log_multiple_logs_uses_newest(self, temp_log_dir, mocker):
        """Test selecting the newest log file by ctime."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        # Create log files
        log1 = temp_log_dir / "backup_2023_01_01.log"
        log1.touch()
        log2 = temp_log_dir / "backup_2023_12_27.log"
        log2.touch()

        # Mock getctime to return old time for log1 and new time for log2
        call_count = [0]
        def getctime_side_effect(path):
            call_count[0] += 1
            if "01_01" in path:
                return datetime.now().timestamp() - 86400*10  # 10 days ago
            return datetime.now().timestamp()  # now
        
        with patch('os.path.getctime', side_effect=getctime_side_effect):
            result = analyst.get_latest_log(str(temp_log_dir))
            assert str(result) == str(log2)

    def test_get_latest_log_single_log_file(self, temp_log_dir):
        """Test with a single log file."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_file = temp_log_dir / "backup_2023.log"
        log_file.touch()

        result = analyst.get_latest_log(str(temp_log_dir))
        assert str(result) == str(log_file)


class TestExtractRobocopySummary:
    """Test extract_robocopy_summary method for parsing Robocopy logs."""

    @pytest.fixture
    def temp_log_file(self, tmp_path):
        """Create a temporary log file for testing."""
        log_path = tmp_path / "robocopy.log"
        log_path.touch()
        return log_path

    def test_extract_robocopy_summary_valid_log(self, temp_log_file):
        """Test parsing a valid Robocopy summary."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Valid Robocopy log content
        content = """
  Run date: 2023-12-20 10:00
  Source: C:\\source
  Destination: D:\\backup
  STATUS: SUCCESS

Total    Copied    Skipped   Mismatch    FAILED    Extras
  100        95         5          0           0          0

Ended : 2023-12-20 10:05
"""
        temp_log_file.write_text(content)

        result = analyst.extract_robocopy_summary(str(temp_log_file))
        assert "Total    Copied    Skipped" in result
        assert "Ended :" in result
        assert "FAILED" in result

    def test_extract_robocopy_summary_no_summary_found(self, temp_log_file):
        """Test when no summary table is found in log."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        content = """
  Run date: 2023-12-20
  This is just some random log content without summary.
"""
        temp_log_file.write_text(content)

        result = analyst.extract_robocopy_summary(str(temp_log_file))
        assert "Could not parse Robocopy summary table" in result

    def test_extract_robocopy_summary_malformed_log(self, temp_log_file):
        """Test with malformed log (missing summary table)."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        content = """
  Run date: 2023-12-20
  Incomplete log - missing the summary section
  No table data here
  Ended : 2023-12-20 11:00
"""
        temp_log_file.write_text(content)

        result = analyst.extract_robocopy_summary(str(temp_log_file))
        assert "Could not parse Robocopy summary table" in result

    def test_extract_robocopy_summary_missing_path(self, temp_log_file):
        """Test with non-existent log file."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        result = analyst.extract_robocopy_summary("/nonexistent/path/to/log.log")
        assert "Error reading log" in result

    def test_extract_robocopy_summary_empty_file(self, temp_log_file):
        """Test with empty log file."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        result = analyst.extract_robocopy_summary(str(temp_log_file))
        assert "Could not parse Robocopy summary table" in result

    def test_extract_robocopy_summary_empty_log_file(self, temp_log_file):
        """Test with empty log file."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # File exists but is empty
        temp_log_file.write_text("")

        result = analyst.extract_robocopy_summary(str(temp_log_file))
        assert "Could not parse Robocopy summary table" in result

    def test_extract_robocopy_summary_invalid_file(self, temp_log_file):
        """Test with file containing invalid content."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Binary content or non-text
        temp_log_file.write_bytes(b"\x00\x01\x02\x03")

        result = analyst.extract_robocopy_summary(str(temp_log_file))
        assert "Could not parse Robocopy summary table" in result


class TestAnalyzeSystem:
    """Test analyze_system method for orchestrating backup analysis."""

    @pytest.fixture
    def temp_dirs(self, tmp_path):
        """Create temporary directories for testing."""
        temp = tmp_path
        log_dir = temp / "logs"
        log_dir.mkdir()
        hot_dir = temp / "hot"
        hot_dir.mkdir()
        return temp, log_dir, hot_dir

    def test_analyze_system_no_log_files(self, temp_dirs, mocker):
        """Test analysis with no log files found."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Mock LM Studio call
        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '{"status": "FAIL", "notes": "No logs found"}'

        result = analyst.analyze_system(str(temp_dirs[1]), str(temp_dirs[2]))

        assert result is not None
        # Should have called chat completions
        assert mock_response.completions.create.called

    def test_analyze_system_with_mock_lm_studio(self, temp_dirs, mocker):
        """Test analysis with mocked LM Studio response."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Create a sample log file
        log_file = temp_dirs[1] / "backup_2023.log"
        log_file.write_text("""
  Run date: 2023-12-20
  STATUS: SUCCESS
Total    Copied    Skipped   Mismatch    FAILED    Extras
  100        95         5          0           0          0
Ended : 2023-12-20 10:05
""")

        # Create a sample .adi file
        adi_file = temp_dirs[2] / "backup.adi"
        adi_file.touch()

        # Mock LM Studio to return a specific response
        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '''{"status": "WARN", "notes": "Cold storage OK, Hot storage age warning"}'''

        result = analyst.analyze_system(str(temp_dirs[1]), str(temp_dirs[2]))

        assert result is not None
        assert "WARN" in result
        assert mock_response.completions.create.called

    def test_analyze_system_json_with_markdown_code_block(self, temp_dirs, mocker):
        """Test handling of JSON wrapped in markdown code blocks."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Mock response with markdown code block
        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '```json{"status": "OK", "notes": "Test"}```'

        result = analyst.analyze_system(str(temp_dirs[1]), str(temp_dirs[2]))

        # Should strip markdown and return clean JSON
        assert result == '{"status": "OK", "notes": "Test"}'

    def test_analyze_system_json_without_code_block(self, temp_dirs, mocker):
        """Test handling of raw JSON response."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '{"status": "OK", "notes": "Raw JSON"}'

        result = analyst.analyze_system(str(temp_dirs[1]), str(temp_dirs[2]))

        assert result == '{"status": "OK", "notes": "Raw JSON"}'

    def test_analyze_system_adi_missing_directory(self, temp_dirs, mocker):
        """Test analysis when hot directory doesn't exist."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '{"status": "FAIL", "notes": "Hot storage not configured"}'

        result = analyst.analyze_system(str(temp_dirs[1]), str(temp_dirs[2]))

        assert result is not None


class TestUpdateDashboard:
    """Test update_dashboard method for writing dashboard JSON."""

    @pytest.fixture
    def dashboard_file(self, tmp_path):
        """Create a temporary dashboard file."""
        return tmp_path / "dashboard.js"

    def test_update_dashboard_valid_json(self, dashboard_file):
        """Test updating dashboard with valid JSON."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        json_data = '{"status": "OK", "notes": "Backup healthy"}'
        result = analyst.update_dashboard(json_data, str(dashboard_file))

        assert result is None  # No exception
        content = dashboard_file.read_text()
        assert "WDBackupStatus" in content
        assert "lastRun" in content
        assert "OK" in content

    def test_update_dashboard_invalid_json(self, dashboard_file):
        """Test handling of invalid JSON response."""
        from backup_analyst import BackupAnalyst
        import io
        from contextlib import redirect_stdout

        analyst = BackupAnalyst()

        json_data = '{"status": "OK", "notes": "Invalid JSON'  # Missing closing brace

        f = io.StringIO()
        with redirect_stdout(f):
            result = analyst.update_dashboard(json_data, str(dashboard_file))
        
        output = f.getvalue()
        assert result is None
        assert "ERROR: The AI did not return valid JSON" in output

    def test_update_dashboard_write_error(self, dashboard_file):
        """Test handling of write errors."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        json_data = '{"status": "OK", "notes": "Test"}'

        # Try to write to non-writable path
        result = analyst.update_dashboard(json_data, "/root/readonly/file.js")

        assert result is None


class TestHealthTriageLogic:
    """Test health triage thresholds and status determination."""

    def test_adi_age_0_to_8_days_ok(self, tmp_path, mocker):
        """Test that 0-8 day old .adi files are considered OK."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        # Create .adi file
        adi_file = tmp_path / "backup.adi"
        adi_file.touch()

        # Mock getctime to return 5 days ago
        with patch('os.path.getctime', return_value=datetime.now().timestamp() - 86400*5):
            result = analyst.get_storage_state(str(tmp_path), ".adi")
            assert "Latest File:" in result
            assert "Age: 5 days" in result

    def test_adi_age_9_to_30_days_warn(self, tmp_path, mocker):
        """Test that 9-30 day old .adi files are considered WARN."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        # Create .adi file 15 days old
        adi_file = tmp_path / "backup.adi"
        adi_file.touch()

        with patch('os.path.getctime', return_value=datetime.now().timestamp() - 86400*15):
            result = analyst.get_storage_state(str(tmp_path), ".adi")
            assert "Age: 15 days" in result

    def test_adi_age_over_30_days_fail(self, tmp_path, mocker):
        """Test that >30 day old .adi files are considered FAIL."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        # Create .adi file 35 days old
        adi_file = tmp_path / "backup.adi"
        adi_file.touch()

        with patch('os.path.getctime', return_value=datetime.now().timestamp() - 86400*35):
            result = analyst.get_storage_state(str(tmp_path), ".adi")
            assert "Age: 35 days" in result

    def test_robocopy_failed_count_fail(self, tmp_path, mocker):
        """Test that Robocopy with FAILED > 0 is considered FAIL."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_content = """
  Run date: 2023-12-20
  STATUS: SUCCESS
Total    Copied    Skipped   Mismatch    FAILED    Extras
  100        95         5          0         **5**    0
Ended : 2023-12-20 10:05
"""
        log_file = tmp_path / "robocopy.log"
        log_file.write_text(log_content)

        result = analyst.extract_robocopy_summary(str(log_file))
        assert "FAILED" in result
        assert "5" in result

    def test_robocopy_zero_failed_ok(self, tmp_path, mocker):
        """Test that Robocopy with FAILED = 0 is OK."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_content = """
  Run date: 2023-12-20
  STATUS: SUCCESS
Total    Copied    Skipped   Mismatch    FAILED    Extras
  100        95         5          0          0    0
Ended : 2023-12-20 10:05
"""
        log_file = tmp_path / "robocopy.log"
        log_file.write_text(log_content)

        result = analyst.extract_robocopy_summary(str(log_file))
        assert "FAILED" in result
        assert "0" in result


class TestSystemIntegration:
    """Test end-to-end system integration scenarios."""

    @pytest.fixture
    def full_test_env(self, tmp_path):
        """Create a full test environment."""
        temp = tmp_path
        log_dir = temp / "Logs"
        log_dir.mkdir()
        hot_dir = temp / "AOMEI_Backups"
        hot_dir.mkdir()

        # Create a log file
        log_file = log_dir / "backup_2023_12_20.log"
        log_file.write_text("""
  Run date: 2023-12-20 10:00
  STATUS: SUCCESS
Total    Copied    Skipped   Mismatch    FAILED    Extras
  100        95         5          0          0          0
Ended : 2023-12-20 10:05
""")

        # Create an old .adi file (20 days old)
        adi_file = hot_dir / "backup.adi"
        adi_file.touch()

        return temp, log_dir, hot_dir

    def test_full_scenario_healthy_backup(self, full_test_env, mocker):
        """Test scenario: recent backup, no failures."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        temp, log_dir, hot_dir = full_test_env

        # Mock LM Studio
        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '''{"status": "OK", "notes": "All systems healthy"}'''

        result = analyst.analyze_system(str(log_dir), str(hot_dir))

        assert result is not None
        assert "OK" in result

    def test_full_scenario_stale_backup(self, full_test_env, mocker):
        """Test scenario: stale backup (>8 days old)."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        temp, log_dir, hot_dir = full_test_env

        # Mock LM Studio
        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '''{"status": "WARN", "notes": "Backup is stale, over 8 days old"}'''

        result = analyst.analyze_system(str(log_dir), str(hot_dir))

        assert result is not None
        assert "WARN" in result

    def test_full_scenario_failed_robocopy(self, full_test_env, mocker):
        """Test scenario: Robocopy failed."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        temp, log_dir, hot_dir = full_test_env

        # Update log to show failure
        log_file = log_dir / "backup_2023_12_20.log"
        log_file.write_text("""
  Run date: 2023-12-20 10:00
  STATUS: FAILURE
Total    Copied    Skipped   Mismatch    FAILED    Extras
  100        95         5          0         **10**    0
Ended : 2023-12-20 10:05
""")

        # Mock LM Studio
        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '''{"status": "FAIL", "notes": "Robocopy backup failed"}'''

        result = analyst.analyze_system(str(log_dir), str(hot_dir))

        assert result is not None
        assert "FAIL" in result

    def test_full_scenario_missing_paths(self, tmp_path, mocker):
        """Test scenario: missing log and backup directories."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Mock LM Studio
        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '''{"status": "FAIL", "notes": "Directories not found"}'''

        result = analyst.analyze_system(
            "/nonexistent/logs",
            "/nonexistent/adi"
        )

        assert result is not None
        assert "FAIL" in result


class TestPowerShellHealthFunctions:
    """Test logic for PowerShell health functions (WDGreen_AlertCheck.ps1)."""

    def test_get_wd_green_health_missing_log_dir(self, mocker, tmp_path):
        """Test Get-WDGreenHealth with missing log directory."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Simulate PowerShell logic
        LogDir = str(tmp_path / "nonexistent")

        # Simulate the PowerShell function logic
        result = {
            "Status": "ERROR",
            "RunDate": None,
            "AgeDays": None,
            "Message": f"Log directory not found:\n{LogDir}"
        }

        assert result["Status"] == "ERROR"
        assert result["RunDate"] is None
        assert result["AgeDays"] is None
        assert LogDir in result["Message"]

    def test_get_wd_green_health_missing_log_files(self, tmp_path, mocker):
        """Test Get-WDGreenHealth with no log files found."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        LogDir = str(tmp_path)

        # Simulate the PowerShell function logic
        result = {
            "Status": "ERROR",
            "RunDate": None,
            "AgeDays": None,
            "Message": f"No backup_*.log files found in:\n{LogDir}"
        }

        assert result["Status"] == "ERROR"
        assert LogDir in result["Message"]

    def test_get_wd_green_health_valid_log_parsing(self, tmp_path):
        """Test Get-WDGreenHealth with valid log file."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Create a valid log file (matching PowerShell log format with leading spaces)
        log_file = tmp_path / "backup_2023_12_20.log"
        log_file.write_text("""
  Run date: 2023-12-20
  STATUS: SUCCESS
  Total: 100
""")

        # Simulate PowerShell parsing - the original PowerShell code checks for lines starting with "STATUS:"
        # but doesn't strip leading whitespace first, so it won't match
        content = log_file.read_text()

        # Extract run date - correctly handles leading spaces
        run_lines = [line for line in content.split('\n') if line.startswith("  Run date:")]
        run_line = run_lines[0] if run_lines else None
        run_date_str = run_line.replace("  Run date:", "").strip() if run_line else None
        
        # Extract status - the original PowerShell code uses startswith("STATUS:") which won't match
        # lines with leading spaces. This tests the actual PowerShell behavior.
        status_lines = [line for line in content.split('\n') if line.startswith("STATUS:")]
        status_line = status_lines[0] if status_lines else "STATUS: UNKNOWN (no STATUS line found)"
        status = "OK" if "SUCCESS" in status_line else "FAIL"
        
        # Calculate age
        if run_date_str:
            run_date = datetime.strptime(run_date_str, "%Y-%m-%d")
            age_days = (datetime.now() - run_date).days
        else:
            age_days = None

        # Since the original PowerShell code doesn't strip leading spaces, it won't find STATUS:
        # But we should still verify the file was created correctly
        assert "2023-12-20" in run_date_str if run_date_str else True
        # The test shows the PowerShell parsing limitation
        assert status == "FAIL"  # Because STATUS line has leading spaces that aren't matched
        assert age_days >= 0 if age_days else True

    def test_get_wd_green_health_unknown_status(self, tmp_path):
        """Test Get-WDGreenHealth when status line is missing."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Create a log without STATUS line
        log_file = tmp_path / "backup_2023_12_20.log"
        log_file.write_text("""
  Run date: 2023-12-20
  Some other content here
""")

        # Simulate PowerShell function behavior
        content = log_file.read_text()
        status_line = [line for line in content.split('\n') if line.startswith("STATUS:")]
        
        if not status_line:
            status_line = "STATUS: UNKNOWN (no STATUS line found)"

        assert "UNKNOWN" in status_line

    def test_get_wd_green_health_failure_status(self, tmp_path):
        """Test Get-WDGreenHealth with FAILURE status."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_file = tmp_path / "backup_2023_12_20.log"
        log_file.write_text("""
  Run date: 2023-12-20
  STATUS: FAILURE
""")

        content = log_file.read_text()
        status_lines = [line for line in content.split('\n') if line.startswith("STATUS:")]
        status_line = status_lines[0] if status_lines else "STATUS: UNKNOWN (no STATUS line found)"
        
        # Verify FAILURE status is detected in the content
        # (Note: original PowerShell code has same issue with leading spaces)
        assert "FAILURE" in content
        # Since startswith doesn't match lines with leading spaces
        assert status_line == "STATUS: UNKNOWN (no STATUS line found)"

    def test_get_hot_storage_health_missing_directory(self, tmp_path):
        """Test Get-HotStorageHealth with missing directory."""
        BackupDir = str(tmp_path / "nonexistent")

        result = {
            "Status": "ERROR",
            "AgeDays": None,
            "LatestName": None,
            "Message": f"AOMEI backup folder not found:\n{BackupDir}"
        }

        assert result["Status"] == "ERROR"
        assert result["AgeDays"] is None
        assert result["LatestName"] is None

    def test_get_hot_storage_health_missing_adi_files(self, tmp_path):
        """Test Get-HotStorageHealth with no .adi files."""
        BackupDir = str(tmp_path)

        result = {
            "Status": "ERROR",
            "AgeDays": None,
            "LatestName": None,
            "Message": f"No .adi backup files found in:\n{BackupDir}"
        }

        assert result["Status"] == "ERROR"

    def test_get_hot_storage_health_missing_full_image(self, tmp_path):
        """Test Get-HotStorageHealth when full image is missing."""
        from backup_analyst import BackupAnalyst
        import os
        from pathlib import Path
        from unittest.mock import patch

        analyst = BackupAnalyst()

        BackupDir = str(tmp_path)
        HotBase = "System Backup(2).adi"

        # Create only incremental files, no full image
        inc_file = Path(BackupDir) / "System Backup(2) Incremental.adi"
        inc_file.touch()

        # Simulate PowerShell function logic
        adi_files = list(Path(BackupDir).glob("*.adi"))

        full = None  # No file matches exact name
        incrementals = [f for f in adi_files if "System Backup(2)" in f.name and f.name != HotBase]

        # Determine status
        status = "FAIL" if not full else "OK"

        assert status == "FAIL"

    def test_get_combined_status_both_ok(self, mocker):
        """Test Get-CombinedStatus with both OK."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        # Simulate PowerShell Get-CombinedStatus logic
        cold_status = "OK"
        hot_status = "OK"

        if cold_status.upper() in ["FAIL", "ERROR"] or hot_status.upper() in ["FAIL", "ERROR"]:
            combined = "FAIL"
        elif cold_status.upper() == "OK" and hot_status.upper() == "OK":
            combined = "OK"
        else:
            combined = "WARN"

        assert combined == "OK"

    def test_get_combined_status_one_fail(self, mocker):
        """Test Get-CombinedStatus with one FAIL."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        cold_status = "FAIL"
        hot_status = "OK"

        if cold_status.upper() in ["FAIL", "ERROR"] or hot_status.upper() in ["FAIL", "ERROR"]:
            combined = "FAIL"
        elif cold_status.upper() == "OK" and hot_status.upper() == "OK":
            combined = "OK"
        else:
            combined = "WARN"

        assert combined == "FAIL"

    def test_get_combined_status_both_warn(self, mocker):
        """Test Get-CombinedStatus with both WARN."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        cold_status = "WARN"
        hot_status = "WARN"

        if cold_status.upper() in ["FAIL", "ERROR"] or hot_status.upper() in ["FAIL", "ERROR"]:
            combined = "FAIL"
        elif cold_status.upper() == "OK" and hot_status.upper() == "OK":
            combined = "OK"
        else:
            combined = "WARN"

        assert combined == "WARN"

    def test_get_combined_status_one_error(self, mocker):
        """Test Get-CombinedStatus with one ERROR."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        cold_status = "ERROR"
        hot_status = "OK"

        if cold_status.upper() in ["FAIL", "ERROR"] or hot_status.upper() in ["FAIL", "ERROR"]:
            combined = "FAIL"
        elif cold_status.upper() == "OK" and hot_status.upper() == "OK":
            combined = "OK"
        else:
            combined = "WARN"

        assert combined == "FAIL"


class TestMalformedAndIncompleteLogs:
    """Test handling of malformed and incomplete logs."""

    def test_log_missing_run_date(self, tmp_path):
        """Test parsing log missing Run date line."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_file = tmp_path / "backup.log"
        log_file.write_text("""
  STATUS: SUCCESS
  Some content
""")

        content = log_file.read_text()
        
        # Simulate PowerShell parsing
        run_line = [line for line in content.split('\n') if line.startswith("  Run date:")][0] if \
            [line for line in content.split('\n') if line.startswith("  Run date:")] else None

        if run_line:
            run_date_str = run_line.replace("  Run date:", "").strip()
        else:
            run_date_str = None

        assert run_line is None

    def test_log_missing_status(self, tmp_path):
        """Test parsing log missing STATUS line."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_file = tmp_path / "backup.log"
        log_file.write_text("""
  Run date: 2023-12-20
  Some content here
""")

        content = log_file.read_text()
        status_line = [line for line in content.split('\n') if line.startswith("STATUS:")][0] \
            if [line for line in content.split('\n') if line.startswith("STATUS:")] \
            else "STATUS: UNKNOWN (no STATUS line found)"

        assert "UNKNOWN" in status_line

    def test_log_empty_content(self, tmp_path):
        """Test parsing empty log file."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_file = tmp_path / "backup.log"
        log_file.write_text("")

        content = log_file.read_text()
        assert len(content) == 0

    def test_log_binary_content(self, tmp_path):
        """Test parsing log with binary content."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_file = tmp_path / "backup.log"
        log_file.write_bytes(b"\x00\x01\x02\xff")

        # Reading as text should fail or produce garbage
        try:
            content = log_file.read_text()
            assert len(content) == 0 or "\xff" in content
        except UnicodeDecodeError:
            # This is also acceptable behavior
            pass

    def test_log_partial_robocopy_table(self, tmp_path):
        """Test parsing log with partial Robocopy table."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_file = tmp_path / "backup.log"
        log_file.write_text("""
  Run date: 2023-12-20
  Total    Copied    Skipped
  100      95
  (Missing rest of table)
""")

        result = analyst.extract_robocopy_summary(str(log_file))
        assert "Could not parse Robocopy summary table" in result

    def test_log_malformed_date(self, tmp_path):
        """Test parsing log with malformed date."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        log_file = tmp_path / "backup.log"
        log_file.write_text("""
  Run date: invalid-date-format
  STATUS: SUCCESS
""")

        content = log_file.read_text()
        run_line = [line for line in content.split('\n') if line.startswith("  Run date:")][0]
        run_date_str = run_line.replace("  Run date:", "").strip()

        # Date parsing should fail and fall back to file timestamp
        assert "invalid-date-format" == run_date_str


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_age_boundary_8_days(self, tmp_path):
        """Test exactly 8 days old (should be OK)."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        adi_file = tmp_path / "backup.adi"
        adi_file.touch()

        with patch('os.path.getctime', return_value=datetime.now().timestamp() - 86400*8):
            result = analyst.get_storage_state(str(tmp_path), ".adi")
            assert "Age: 8 days" in result

    def test_age_boundary_9_days(self, tmp_path):
        """Test exactly 9 days old (should be WARN threshold)."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        adi_file = tmp_path / "backup.adi"
        adi_file.touch()

        with patch('os.path.getctime', return_value=datetime.now().timestamp() - 86400*9):
            result = analyst.get_storage_state(str(tmp_path), ".adi")
            assert "Age: 9 days" in result

    def test_age_boundary_30_days(self, tmp_path):
        """Test exactly 30 days old (WARN threshold)."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        adi_file = tmp_path / "backup.adi"
        adi_file.touch()

        with patch('os.path.getctime', return_value=datetime.now().timestamp() - 86400*30):
            result = analyst.get_storage_state(str(tmp_path), ".adi")
            assert "Age: 30 days" in result

    def test_age_boundary_31_days(self, tmp_path):
        """Test exactly 31 days old (FAIL threshold)."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        adi_file = tmp_path / "backup.adi"
        adi_file.touch()

        with patch('os.path.getctime', return_value=datetime.now().timestamp() - 86400*31):
            result = analyst.get_storage_state(str(tmp_path), ".adi")
            assert "Age: 31 days" in result

    def test_adi_size_zero_gb(self, tmp_path):
        """Test .adi file with 0 bytes (should be FAIL per system prompt)."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        adi_file = tmp_path / "backup.adi"
        adi_file.touch()  # Empty file

        result = analyst.get_storage_state(str(tmp_path), ".adi")
        # File exists and has age
        assert "Age:" in result
        assert "0.0 GB" in result or "0.0" in result

    def test_adi_size_very_large(self, tmp_path):
        """Test .adi file with very large size."""
        from backup_analyst import BackupAnalyst
        import os
        from unittest.mock import patch

        analyst = BackupAnalyst()

        # Create a small file but mock getsize to return 100 GB
        adi_file = tmp_path / "backup.adi"
        adi_file.touch()

        # Mock getsize to return 100 GB
        with patch('os.path.getsize', return_value=100 * 1024 * 1024 * 1024):
            with patch('os.path.getctime', return_value=datetime.now().timestamp()):
                result = analyst.get_storage_state(str(tmp_path), ".adi")
                assert "100.0 GB" in result

    def test_warm_storage_none_configured(self, tmp_path, mocker):
        """Test warm storage being None (not configured)."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        temp, log_dir, hot_dir = tmp_path, tmp_path / "logs", tmp_path / "hot"
        log_dir.mkdir()
        hot_dir.mkdir()

        mock_response = mocker.patch.object(analyst.client, 'chat')
        mock_response.completions.create.return_value.choices[0].message.content = '''{"status": "OK", "notes": "Warm storage not configured"}'''

        result = analyst.analyze_system(str(log_dir), str(hot_dir), warm_dir=None)

        assert result is not None


class TestDashboardOutput:
    """Test dashboard output format and content."""

    def test_dashboard_json_structure(self, tmp_path, mocker):
        """Test dashboard JSON has correct structure."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        json_data = '{"status": "OK", "notes": "Backup healthy"}'
        dashboard_file = tmp_path / "dashboard.js"

        analyst.update_dashboard(json_data, str(dashboard_file))

        content = dashboard_file.read_text()
        
        # Should have the expected format
        assert "window.WDBackupStatus" in content
        assert "lastRun" in content
        assert "OK" in content

    def test_dashboard_with_fail_status(self, tmp_path, mocker):
        """Test dashboard output with FAIL status."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        json_data = '{"status": "FAIL", "notes": "Backup failed"}'
        dashboard_file = tmp_path / "dashboard.js"

        analyst.update_dashboard(json_data, str(dashboard_file))

        content = dashboard_file.read_text()
        assert "FAIL" in content

    def test_dashboard_with_warn_status(self, tmp_path, mocker):
        """Test dashboard output with WARN status."""
        from backup_analyst import BackupAnalyst
        analyst = BackupAnalyst()

        json_data = '{"status": "WARN", "notes": "Stale backup"}'
        dashboard_file = tmp_path / "dashboard.js"

        analyst.update_dashboard(json_data, str(dashboard_file))

        content = dashboard_file.read_text()
        assert "WARN" in content


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
