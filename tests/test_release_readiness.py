from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_portfolio_documentation_and_screenshots_exist():
    required = (
        "docs/demo-guide.md",
        "docs/testing-and-acceptance.md",
        "docs/portfolio-case-study.md",
        "docs/security-and-privacy.md",
        "docs/phase-8-agent.md",
        "docs/PeopleOps-Assurance-Lab-Portfolio-Presentation.pptx",
        "docs/screenshots/overview.jpg",
        "docs/screenshots/lifecycle.jpg",
        "docs/screenshots/reporting.jpg",
        "docs/screenshots/capacity.jpg",
        "docs/screenshots/ai-review.jpg",
    )
    for relative_path in required:
        path = PROJECT_ROOT / relative_path
        assert path.exists(), f"Missing portfolio artifact: {relative_path}"
        assert path.stat().st_size > 0


def test_readme_links_the_portfolio_resources():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    for target in (
        "docs/demo-guide.md",
        "docs/testing-and-acceptance.md",
        "docs/portfolio-case-study.md",
        "docs/security-and-privacy.md",
        "docs/architecture.md",
        "docs/progress-log.md",
        "docs/phase-8-agent.md",
    ):
        assert target in readme


def test_streamlit_secret_files_and_backups_are_ignored():
    ignore_text = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".streamlit/secrets.toml*" in ignore_text
    assert "!.streamlit/secrets.toml.example" in ignore_text
    assert "*.swp" in ignore_text


def test_cross_platform_ci_and_public_security_guidance_exist():
    workflow = (PROJECT_ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    for operating_system in ("ubuntu-latest", "macos-latest", "windows-latest"):
        assert operating_system in workflow
    assert "python -m pytest -q" in workflow
    assert (PROJECT_ROOT / "SECURITY.md").exists()


def test_readme_discloses_ai_assistance_and_has_cross_platform_setup():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert "AI-assisted learning and portfolio project" in readme
    assert "On Linux or macOS" in readme
    assert "On Windows PowerShell" in readme


def test_documentation_repeats_the_synthetic_data_boundary():
    for relative_path in (
        "README.md",
        "docs/demo-guide.md",
        "docs/testing-and-acceptance.md",
        "docs/portfolio-case-study.md",
        "docs/security-and-privacy.md",
    ):
        assert "synthetic" in (PROJECT_ROOT / relative_path).read_text(encoding="utf-8").lower()
