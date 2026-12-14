import io
import json
import os
import subprocess
import sys
import sysconfig
from pathlib import Path
from shutil import which

import pytest

from reprocheck.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "synthetic"


def test_report_is_deterministic_and_location_independent(tmp_path, capsys):
    outputs = []
    for root_name, filenames in [
        ("left", ["b_test.py", "a_test.py"]),
        ("right", ["a_test.py", "b_test.py"]),
    ]:
        root = tmp_path / root_name
        root.mkdir()
        for name in filenames:
            (root / name).write_text("# secret-value-placeholder\n", encoding="utf-8")
        assert main(["scan", str(root), "--format", "json"]) == 0
        outputs.append(capsys.readouterr().out)
    assert outputs[0] == outputs[1]
    assert str(tmp_path) not in outputs[0]
    assert "secret-value-placeholder" not in outputs[0]
    checks = {check["id"]: check for check in json.loads(outputs[0])["checks"]}
    assert checks["testing.test_files"]["evidence_paths"] == ["a_test.py", "b_test.py"]


@pytest.mark.parametrize(
    ("encoding", "threshold", "exit_code", "display_name"),
    [
        ("cp1252", "10", 0, r"test_café_\u6e2c.py"),
        ("cp1252", "11", 1, r"test_café_\u6e2c.py"),
        ("utf-8", "10", 0, "test_café_測.py"),
    ],
)
def test_text_output_escapes_only_unencodable_paths(
    tmp_path, monkeypatch, capsys, encoding, threshold, exit_code, display_name
):
    (tmp_path / "test_café_測.py").write_text("# evidence\n", encoding="utf-8")
    raw = io.BytesIO()
    with io.TextIOWrapper(raw, encoding=encoding, errors="strict") as stdout:
        with monkeypatch.context() as patch:
            patch.setattr(sys, "stdout", stdout)
            assert main(["scan", str(tmp_path), "--min-score", threshold]) == exit_code
        assert f"Evidence: '{display_name}'" in raw.getvalue().decode(encoding)
    assert not capsys.readouterr().err


def test_json_stdout_is_independent_of_stream_encoding(tmp_path, monkeypatch):
    filename = "test_café_測.py"
    (tmp_path / filename).write_text("# evidence\n", encoding="utf-8")
    reports = []
    for encoding in ("cp1252", "utf-8"):
        raw = io.BytesIO()
        with io.TextIOWrapper(raw, encoding=encoding, errors="strict") as stdout:
            with monkeypatch.context() as patch:
                patch.setattr(sys, "stdout", stdout)
                assert main(["scan", str(tmp_path), "--format", "json"]) == 0
            reports.append(raw.getvalue())
    assert reports[0] == reports[1]
    checks = {check["id"]: check for check in json.loads(reports[0])["checks"]}
    assert checks["testing.test_files"]["evidence_paths"] == [filename]


def test_text_and_threshold_boundaries(tmp_path, capsys):
    assert main(["scan", str(tmp_path), "--min-score", "0"]) == 0
    captured = capsys.readouterr()
    assert "readiness score: 0/100" in captured.out
    assert "MISSING" in captured.out
    assert "Declare the supported Python version" in captured.out
    assert not captured.err
    assert main(["scan", str(EXAMPLE), "--min-score", "100"]) == 0
    assert "readiness score: 100/100" in capsys.readouterr().out


def test_below_threshold_still_writes_report(tmp_path, capsys):
    output = tmp_path / "report.json"
    output.write_text("old report", encoding="utf-8")
    assert (
        main(
            ["scan", str(tmp_path), "--format", "json", "--min-score", "1", "--output", str(output)]
        )
        == 1
    )
    assert json.loads(output.read_text(encoding="utf-8"))["overall_score"] == 0
    assert not capsys.readouterr().out


@pytest.mark.parametrize("value", ["-1", "101", "3.5", "bad"])
def test_invalid_threshold_is_usage_error(tmp_path, capsys, value):
    with pytest.raises(SystemExit, match="2"):
        main(["scan", str(tmp_path), "--min-score", value])
    assert "integer from 0 to 100" in capsys.readouterr().err


@pytest.mark.parametrize("existing_file", [True, False])
def test_scan_path_must_be_a_directory(tmp_path, capsys, existing_file):
    path = tmp_path / "invalid"
    if existing_file:
        path.touch()
    assert main(["scan", str(path)]) == 2
    captured = capsys.readouterr()
    assert "directory" in captured.err
    assert not captured.out


@pytest.mark.parametrize("missing_parent", [True, False])
def test_output_errors_return_two(tmp_path, capsys, missing_parent):
    output = tmp_path / "missing" / "report.json" if missing_parent else tmp_path
    assert main(["scan", str(tmp_path), "--output", str(output), "--min-score", "1"]) == 2
    captured = capsys.readouterr()
    assert "Cannot write report" in captured.err
    assert not captured.out


def test_help_and_version(capsys):
    with pytest.raises(SystemExit, match="0"):
        main(["--help"])
    assert "scan" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="0"):
        main(["--version"])
    assert capsys.readouterr().out == "reprocheck 0.1.0\n"


@pytest.fixture
def console_script():
    # The current interpreter's scripts directory is available even without activation.
    executable = which("reprocheck", path=sysconfig.get_path("scripts"))
    assert executable is not None
    return executable


def test_installed_console_script(console_script):
    result = subprocess.run(
        [console_script, "--version"], capture_output=True, text=True, check=True
    )
    assert result.stdout == "reprocheck 0.1.0\n"


def test_closed_output_pipe_returns_two(console_script, tmp_path):
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as stream:
        result = subprocess.run(
            [console_script, "scan", str(tmp_path), "--format", "json"],
            stdout=stream,
            stderr=subprocess.PIPE,
            check=False,
        )
    assert result.returncode == 2
    assert b"Cannot write report" in result.stderr
