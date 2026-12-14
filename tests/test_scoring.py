from pathlib import Path

import pytest

from reprocheck.report import format_text, scan

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "synthetic"


def by_id(report):
    return {check["id"]: check for check in report["checks"]}


def test_empty_repository_reports_the_complete_rubric(tmp_path):
    report = scan(tmp_path)
    assert report["schema_version"] == "1.0"
    assert report["overall_score"] == 0
    assert report["max_score"] == 100
    assert [(row["category"], row["max_points"]) for row in report["categories"]] == [
        ("Environment", 20),
        ("Dependencies", 25),
        ("Execution", 20),
        ("Testing", 15),
        ("Determinism", 10),
        ("Data and Artifacts", 10),
    ]
    assert len(by_id(report)) == 15
    for check in report["checks"]:
        assert check["status"] == "missing"
        assert check["awarded_points"] == 0
        assert check["evidence_paths"] == []
        assert check["recommendation"]


def test_synthetic_example_scores_full_points():
    report = scan(EXAMPLE)
    checks = by_id(report)
    assert report["overall_score"] == 100
    assert sum(check["awarded_points"] for check in checks.values()) == 100
    assert checks["environment.instructions"]["evidence_paths"] == ["README.md"]
    assert checks["dependencies.pinned_requirements"]["evidence_paths"] == ["requirements.txt"]
    assert checks["testing.ci"]["evidence_paths"] == [".github/workflows/test.yml"]
    assert checks["determinism.seed"]["evidence_paths"] == ["sample.py"]


def test_alternate_checks_share_points(tmp_path):
    (tmp_path / "Dockerfile").write_text("FROM python:3.12\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("## Environment\nUse Python 3.12.\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    (tmp_path / "requirements-dev.txt").write_text("demo==1.0 # note\n", encoding="utf-8")
    report = scan(tmp_path)
    checks = by_id(report)
    for preferred, alternate in [
        ("environment.configuration", "environment.instructions"),
        ("dependencies.lock_file", "dependencies.pinned_requirements"),
    ]:
        assert checks[preferred]["score_group"] == checks[alternate]["score_group"]
        assert checks[preferred]["awarded_points"] == 10
        assert checks[alternate]["status"] == "pass"
        assert checks[alternate]["awarded_points"] == 0
    assert report["overall_score"] == 35


def test_text_only_labels_missing_satisfied_alternatives_optional(tmp_path):
    (tmp_path / ".python-version").write_text("3.12\n", encoding="utf-8")
    (tmp_path / "Dockerfile").write_text("FROM python:3.12\n", encoding="utf-8")
    report = scan(tmp_path)
    checks = by_id(report)
    rendered = format_text(report)
    for check_id, label in [
        ("execution.setup", "Recommendation"),
        ("dependencies.lock_file", "Recommendation"),
        ("environment.instructions", "Optional"),
    ]:
        assert checks[check_id]["status"] == "missing"
        assert f"[{check_id}]\n          {label}: {checks[check_id]['recommendation']}" in rendered


@pytest.mark.parametrize(
    "entry",
    [
        "demo>=1.0",
        "demo==1.*",
        "demo==1.0; os_name == 'nt'",
        "-r other.txt",
        "demo==1.0 --hash=sha256:0000",
    ],
)
def test_pinning_requires_every_file_and_entry(tmp_path, entry):
    (tmp_path / "requirements.txt").write_text("core[fast]==1.0+cpu\n", encoding="utf-8")
    nested = tmp_path / "requirements"
    nested.mkdir()
    (nested / "dev.txt").write_text(f"demo==1.0\n{entry}\n", encoding="utf-8")
    checks = by_id(scan(tmp_path))
    assert checks["dependencies.declaration"]["evidence_paths"] == [
        "requirements.txt",
        "requirements/dev.txt",
    ]
    assert checks["dependencies.pinned_requirements"]["status"] == "missing"


@pytest.mark.parametrize(
    "metadata",
    [
        '[project]\nrequires-python = ">=3.12"\ndependencies = []\n',
        '[tool.poetry.dependencies]\npython = "^3.12"\ndemo = "1.0"\n',
    ],
)
def test_python_and_dependencies_from_pep621_and_poetry(tmp_path, metadata):
    (tmp_path / "pyproject.toml").write_text(metadata, encoding="utf-8")
    checks = by_id(scan(tmp_path))
    assert checks["environment.python_version"]["evidence_paths"] == ["pyproject.toml"]
    assert checks["dependencies.declaration"]["evidence_paths"] == ["pyproject.toml"]


def test_documentation_headings_and_commands(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text(
        "Data Sources\n============\nProvided with the publication.\n\n"
        "## Outputs\n\n## Determinism\nRandomness is controlled.\n"
        "```sh\n# Checksums\nsha256sum data\n$ python -m pip install .\n"
        'PS> uv run python "my script.py"\n```\n',
        encoding="utf-8",
    )
    checks = by_id(scan(tmp_path))
    for check in ("execution.setup", "execution.run", "determinism.policy", "data.sources"):
        assert checks[check]["evidence_paths"] == ["docs/guide.md"]
    for check in ("data.outputs", "data.integrity"):
        assert checks[check]["status"] == "missing"


def test_markdown_data_source_prose_before_opening_fence(tmp_path):
    (tmp_path / "README.md").write_text(
        "## Data sources\nInputs are included in this repository.\n```\ninputs.csv\n```\n",
        encoding="utf-8",
    )
    assert by_id(scan(tmp_path))["data.sources"]["evidence_paths"] == ["README.md"]


def test_markdown_execution_command_before_tilde_fence(tmp_path):
    (tmp_path / "README.md").write_text(
        "python run.py\n~~~\nExpected output\n~~~\n", encoding="utf-8"
    )
    assert by_id(scan(tmp_path))["execution.run"]["evidence_paths"] == ["README.md"]


def test_rst_tilde_underlined_headings(tmp_path):
    (tmp_path / "README.rst").write_text(
        "Data sources\n~~~~~~~~~~~~\nInputs are generated locally.\n\n"
        "Outputs\n~~~~~~~\nThe script writes a CSV file.\n",
        encoding="utf-8",
    )
    checks = by_id(scan(tmp_path))
    assert checks["data.sources"]["evidence_paths"] == ["README.rst"]
    assert checks["data.outputs"]["evidence_paths"] == ["README.rst"]


@pytest.mark.parametrize(
    "command",
    [
        r".venv\Scripts\Activate.ps1",
        r".\.venv\Scripts\Activate.ps1",
        ".venv/Scripts/Activate.ps1",
        "./.venv/Scripts/Activate.ps1",
    ],
)
def test_relative_powershell_activation(tmp_path, command):
    (tmp_path / "README.md").write_text(f"PS> {command}\n", encoding="utf-8")
    checks = by_id(scan(tmp_path))
    assert checks["environment.instructions"]["evidence_paths"] == ["README.md"]
    assert checks["execution.setup"]["evidence_paths"] == ["README.md"]


@pytest.mark.parametrize(
    "command",
    [
        r"C:\.venv\Scripts\Activate.ps1",
        r"\\server\share\Scripts\Activate.ps1",
        "/.venv/Scripts/Activate.ps1",
        ".venv/Scripts/Activate.ps1.bak",
    ],
)
def test_non_relative_or_inexact_powershell_activation(tmp_path, command):
    (tmp_path / "README.md").write_text(f"PS> {command}\n", encoding="utf-8")
    checks = by_id(scan(tmp_path))
    assert checks["environment.instructions"]["status"] == "missing"
    assert checks["execution.setup"]["status"] == "missing"


def test_seed_uses_ast_imports_and_literals_and_never_executes(tmp_path):
    (tmp_path / "positive.py").write_bytes(
        b"# coding: latin-1\n# pi\xf1ata\nfrom numpy.random import default_rng as rng\n"
        b"rng(seed=-42)\nraise RuntimeError('must not run')\n"
    )
    (tmp_path / "negative.py").write_text(
        'import random\n# random.seed(10)\nexample = "random.seed(10)"\n'
        "random.seed(SEED)\nrandom.seed(True)\nother.seed(10)\n",
        encoding="utf-8",
    )
    assert by_id(scan(tmp_path))["determinism.seed"]["evidence_paths"] == ["positive.py"]
