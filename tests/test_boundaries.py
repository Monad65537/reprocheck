import os
import subprocess
from types import SimpleNamespace

import pytest

from reprocheck import checks, files
from reprocheck.cli import main
from reprocheck.files import ScanError
from reprocheck.report import scan


def test_excluded_paths_and_custom_virtual_environment(tmp_path):
    for name in [".git", "node_modules", ".venv", "__pycache__", "dist", "demo.egg-info", "custom"]:
        excluded = tmp_path / name
        excluded.mkdir()
        (excluded / "test_hidden.py").write_text("invalid Python!", encoding="utf-8")
    (tmp_path / "custom" / "pyvenv.cfg").touch()
    assert scan(tmp_path)["overall_score"] == 0


def test_symlinks_are_not_followed(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    external_source = outside / "test_outside.py"
    external_source.write_text("invalid Python!", encoding="utf-8")
    try:
        (root / "external").symlink_to(outside, target_is_directory=True)
        (root / "cycle").symlink_to(root, target_is_directory=True)
        (root / "test_link.py").symlink_to(external_source)
    except OSError as exc:
        pytest.skip(f"Symlink creation is unavailable: {exc.strerror}")
    assert scan(root)["overall_score"] == 0
    with pytest.raises(ScanError, match="cannot itself be a link"):
        scan(root / "external")
    (outside / "nested").mkdir()
    with pytest.raises(ScanError, match="pass through one"):
        scan(root / "external" / "nested")


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are platform-specific")
def test_windows_junction_is_not_followed(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "test_external.py").write_text("invalid Python!", encoding="utf-8")
    junction = root / "external"
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", r"root\external", "outside"],
        cwd=tmp_path,
        capture_output=True,
    )
    if result.returncode and not junction.is_junction():
        pytest.skip("Windows did not permit creating the test junction.")
    result.check_returncode()
    assert junction.is_junction()
    assert scan(root)["overall_score"] == 0
    with pytest.raises(ScanError, match="cannot itself be a link"):
        scan(junction)


@pytest.mark.skipif(os.name != "nt", reason="UNC paths are platform-specific")
def test_unc_path_is_rejected_before_inspection(capsys):
    assert main(["scan", r"\\invalid.invalid\share"]) == 2
    assert "local drive" in capsys.readouterr().err


@pytest.mark.skipif(os.name != "nt", reason="UNC paths are platform-specific")
def test_unc_output_is_rejected(tmp_path, capsys):
    assert main(["scan", str(tmp_path), "--output", r"\\invalid.invalid\share\report"]) == 2
    assert "Cannot write report" in capsys.readouterr().err


def test_entry_limit_counts_excluded_entries(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "MAX_ENTRIES", 1)
    (tmp_path / ".git").mkdir()
    (tmp_path / "dist").mkdir()
    with pytest.raises(ScanError, match="entry limit"):
        scan(tmp_path)


def test_depth_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "MAX_DEPTH", 1)
    (tmp_path / "first" / "second").mkdir(parents=True)
    with pytest.raises(ScanError, match="depth limit"):
        scan(tmp_path)


@pytest.mark.parametrize("limit_name,limit", [("MAX_FILE_BYTES", 4), ("MAX_TOTAL_BYTES", 8)])
def test_read_limits(tmp_path, monkeypatch, limit_name, limit):
    monkeypatch.setattr(files, limit_name, limit)
    (tmp_path / "a.py").write_bytes(b"# x\n")
    (tmp_path / "b.py").write_bytes(b"# xy\n")
    with pytest.raises(ScanError, match="Read limit exceeded at 'b.py'"):
        scan(tmp_path)


def test_unreadable_directory_fails_scan(tmp_path, monkeypatch):
    inaccessible = tmp_path / "inaccessible"
    inaccessible.mkdir()
    original = os.scandir

    def scandir(path):
        if path == inaccessible:
            raise PermissionError
        return original(path)

    monkeypatch.setattr(os, "scandir", scandir)
    with pytest.raises(ScanError, match="Cannot inspect directory 'inaccessible'"):
        scan(tmp_path)


def test_parser_warnings_do_not_expose_source(tmp_path, capsys, recwarn):
    (tmp_path / "source.py").write_text('value = "hidden-value\\q"\n', encoding="utf-8")
    assert main(["scan", str(tmp_path)]) == 0
    assert not capsys.readouterr().err
    assert not recwarn


def test_ast_memory_error_is_a_clean_operational_failure(tmp_path, monkeypatch, capsys):
    (tmp_path / "source.py").write_text("value = 42\n", encoding="utf-8")

    def fail_to_parse(_source):
        raise MemoryError

    monkeypatch.setattr(checks, "ast", SimpleNamespace(parse=fail_to_parse))
    assert main(["scan", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert captured.err == "reprocheck: Cannot parse Python source in 'source.py'.\n"


@pytest.mark.parametrize(
    "filename,content,error",
    [
        ("pyproject.toml", b'[project\nvalue = "hidden-value"', "Malformed TOML"),
        ("README.md", b"\xffhidden-value", "Expected UTF-8 text"),
        ("requirements.txt", b"\xffhidden-value", "Expected UTF-8 text"),
        ("source.py", b"broken = ('hidden-value'\n", "Cannot parse Python source"),
        ("source.py", b"# coding: fictitious\n# hidden-value", "Cannot parse Python source"),
    ],
)
def test_malformed_files_fail_without_source_contents(tmp_path, capsys, filename, content, error):
    (tmp_path / filename).write_bytes(content)
    output = tmp_path / "report.json"
    output.write_text("old report", encoding="utf-8")
    assert main(["scan", str(tmp_path), "--format", "json", "--output", str(output)]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert error in captured.err
    assert filename in captured.err
    assert "hidden-value" not in captured.err
    assert output.read_text(encoding="utf-8") == "old report"
