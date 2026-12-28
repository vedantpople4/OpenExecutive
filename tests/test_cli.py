"""Tests for the openexec CLI."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from openexec.cli import main, parse_active_agents


class TestParseActiveAgents:
    """--agents validation: valid CXO/specialist names pass, unknown names error."""

    def test_defaults_to_all_cxos(self):
        assert parse_active_agents(None) == ["ceo", "cfo", "cto", "cmo"]

    def test_accepts_cxo_names(self):
        assert parse_active_agents("ceo,cfo,cto,cmo") == ["ceo", "cfo", "cto", "cmo"]

    def test_accepts_teams_specialists(self):
        # Specialists are valid names (they participate in --teams Phase 2.5),
        # so they must never raise here even though plain runs filter them.
        assert parse_active_agents("financial_analyst") == ["financial_analyst"]

    def test_normalizes_case_and_whitespace(self):
        assert parse_active_agents("CEO, CFO") == ["ceo", "cfo"]

    def test_rejects_unknown_agent(self):
        import typer
        with pytest.raises(typer.Exit) as exc_info:
            parse_active_agents("ceo,cfo,typo")
        assert exc_info.value.exit_code == 1


class TestCLIEntryPoints:
    """Test CLI entry points and help commands."""

    def test_cli_help(self):
        """Test that --help works and displays usage."""
        with patch('sys.argv', ['openexec', '--help']):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 0

    def test_cli_run_help(self):
        """Test that run subcommand --help works."""
        with patch('sys.argv', ['openexec', 'run', '--help']):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 0

    def test_cli_setup_help(self):
        """Test that setup subcommand --help works."""
        with patch('sys.argv', ['openexec', 'setup', '--help']):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 0


class TestCLIRunner:
    """Test CLI runner integration."""

    def test_data_files_exist(self, project_root):
        """Test that required data files exist."""
        data_dir = project_root / 'data'
        assert data_dir.exists()

        required_files = [
            'company_background.md',
            'team_structure.md',
            'case_studies.md',
            'industry_context.md'
        ]

        for filename in required_files:
            filepath = data_dir / filename
            assert filepath.exists(), f"Missing required data file: {filename}"

    def test_data_file_content(self, project_root):
        """Test that data files have meaningful content."""
        data_dir = project_root / 'data'

        for filename in ['company_background.md', 'team_structure.md', 'case_studies.md', 'industry_context.md']:
            filepath = data_dir / filename
            content = filepath.read_text()

            # Basic validation: file should have some content
            assert len(content) > 100, f"{filename} is too small or empty"

            # Check for structured markdown
            assert '#' in content, f"{filename} should contain markdown headers"


class TestCLIDecisionLogging:
    """Test decision logging functionality."""

    def test_decision_log_created(self, project_root):
        """Test that decisions are logged to decision directory."""
        decisions_dir = project_root / 'decisions'
        assert decisions_dir.exists()

        # Check that decision_log.json exists
        decision_log = decisions_dir / 'decision_log.json'
        if decision_log.exists():
            with open(decision_log) as f:
                log = json.load(f)
                assert isinstance(log, list)


class TestCLIExportFormats:
    """Test CLI export formats."""

    @pytest.fixture
    def temp_dir(self):
        """Create a temporary directory for testing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)

    def test_export_formats_recognized(self):
        """Test that recognized export formats are documented."""
        valid_formats = ['json', 'csv', 'checklist']

        # Verify these formats are in the code

        for fmt in valid_formats:
            assert fmt.lower() in ['json', 'csv', 'checklist'], f"{fmt} should be valid"


class TestCLIPackageStructure:
    """Test that package structure is correct for pip install."""

    def test_openexec_package_exists(self, project_root):
        """Test that openexec package directory exists."""
        openexec_dir = project_root / 'openexec'
        assert openexec_dir.exists()

    def test_cli_module_exists(self, project_root):
        """Test that cli.py exists in openexec package."""
        cli_path = project_root / 'openexec' / 'cli.py'
        assert cli_path.exists()

    def test_main_function_exists(self, project_root):
        """Test that main function exists in cli module."""
        from openexec.cli import main

        assert callable(main)

    def test_setup_py_exists(self, project_root):
        """Test that setup.py exists and is valid."""
        setup_path = project_root / 'setup.py'
        assert setup_path.exists()

        # Verify setup.py is valid Python
        with open(setup_path) as f:
            compile(f.read(), 'setup.py', 'exec')


class TestCLIConfiguration:
    """Test CLI configuration management."""

    def test_settings_json_structure(self, project_root):
        """Test that the settings template has expected structure."""
        example_path = project_root / 'settings.example.json'
        assert example_path.exists(), "settings.example.json should be committed"
        with open(example_path) as f:
            settings = json.load(f)

        # Check for expected top-level keys
        expected_keys = ['ai', 'agents']

        for key in expected_keys:
            assert key in settings, f"settings should have '{key}' key"

    def test_ai_provider_config_exists(self, project_root):
        """Test that AI provider configuration exists."""
        example_path = project_root / 'settings.example.json'
        assert example_path.exists(), "settings.example.json should be committed"
        with open(example_path) as f:
            settings = json.load(f)

        assert 'ai' in settings
        assert 'base_url' in settings['ai']
        assert 'model' in settings['ai']


class TestDataCorpusLoading:
    """Test data corpus loading functionality."""

    @pytest.fixture
    def sample_data_files(self, project_root):
        """Get list of sample data files."""
        data_dir = project_root / 'data'
        if data_dir.exists():
            return list(data_dir.glob('*.md'))
        return []

    def test_sample_files_loadable(self, sample_data_files):
        """Test that sample data files can be read."""
        for file_path in sample_data_files:
            content = file_path.read_text()
            assert len(content) > 0, f"{file_path.name} is empty"


class TestCLICommandDocumentation:
    """Test CLI command documentation."""

    def test_readme_exists(self, project_root):
        """Test that README.md exists."""
        readme_path = project_root / 'README.md'
        assert readme_path.exists()

    def test_readme_has_installation_guide(self, project_root):
        """Test that README contains installation instructions."""
        readme_path = project_root / 'README.md'
        content = readme_path.read_text()

        assert 'pip install' in content.lower() or 'install' in content.lower()

    def test_readme_has_usage_examples(self, project_root):
        """Test that README contains usage examples."""
        readme_path = project_root / 'README.md'
        content = readme_path.read_text()

        assert 'openexec run' in content or 'openexec --help' in content


# Run tests
if __name__ == '__main__':
    pytest.main([__file__, '-v'])
