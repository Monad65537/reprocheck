"""Gather evidence paths for the supported repository conventions."""

import ast
import re
import tomllib
import warnings
from collections import defaultdict
from pathlib import PurePosixPath

from .files import RepositoryFiles, ScanError

ENVIRONMENT_FILES = {
    "environment.yml",
    "environment.yaml",
    "pipfile",
    "tox.ini",
    "dockerfile",
    ".devcontainer/devcontainer.json",
}
LOCK_FILES = {"uv.lock", "poetry.lock", "pipfile.lock", "pdm.lock", "pylock.toml", "conda-lock.yml"}
CI_FILES = {".gitlab-ci.yml", "azure-pipelines.yml", ".circleci/config.yml"}
DOC_STEMS = {
    "readme",
    "contributing",
    "reproducibility",
    "reproduction",
    "install",
    "usage",
    "data",
}
DOC_SUFFIXES = {".md", ".rst", ".txt"}

PYTHON_VERSION = re.compile(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?")
PACKAGE = r"[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?(?:\[[a-z0-9_,.-]+\])?"
DECLARATION = re.compile(rf"{PACKAGE}(?:\s*$|\s*[<>=!~;@])", re.IGNORECASE)
PIN = re.compile(rf"{PACKAGE}\s*==\s*[0-9][a-z0-9.!+_-]*", re.IGNORECASE)

PYTHON_COMMAND = r"(?:python(?:3(?:\.\d+)?)?|py)"
ENVIRONMENT_COMMAND = (
    rf"(?:{PYTHON_COMMAND}\s+-m\s+venv|uv\s+venv|conda\s+(?:env\s+create|create|activate)"
    r"|poetry\s+env\s+use|source\s+\S+/bin/activate"
    r"|(?:[^\\/\s:\"']+[\\/])*Scripts[\\/]Activate\.ps1)"
)
SETUP_COMMAND = re.compile(
    rf"^(?:{ENVIRONMENT_COMMAND}|(?:{PYTHON_COMMAND}\s+-m\s+)?pip3?\s+install"
    r"|uv\s+(?:sync|pip\s+install)|poetry\s+install|pipenv\s+(?:install|sync))(?:\s|$)",
    re.IGNORECASE,
)
ENV_COMMAND = re.compile(rf"^{ENVIRONMENT_COMMAND}(?:\s|$)", re.IGNORECASE)
EXECUTION_COMMAND = re.compile(
    rf"^(?:(?:uv|poetry)\s+run\s+)?{PYTHON_COMMAND}\s+"
    r"""(?:"[^"]+\.py"|'[^']+\.py'|[^\s-]\S*\.py"""
    r"|-m\s+(?!(?:pip|venv|pytest|ensurepip|build)(?:\.|\s|$))[a-z_]\w*(?:\.[a-z_]\w*)*)"
    r"(?:\s|$)",
    re.IGNORECASE,
)

SECTION_HEADINGS = {
    "environment": "environment.instructions",
    "python environment": "environment.instructions",
    "virtual environment": "environment.instructions",
    "determinism": "determinism.policy",
    "randomness": "determinism.policy",
    "random seeds": "determinism.policy",
    "randomness policy": "determinism.policy",
    "data sources": "data.sources",
    "input data": "data.sources",
    "datasets": "data.sources",
    "outputs": "data.outputs",
    "output artifacts": "data.outputs",
    "generated artifacts": "data.outputs",
    "data integrity": "data.integrity",
    "artifact integrity": "data.integrity",
    "integrity verification": "data.integrity",
    "checksums": "data.integrity",
}

MD_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
MD_UNDERLINE = re.compile(r"(=+|-+)")
RST_UNDERLINE = re.compile(r"([=~^\"`:#*+-])\1{2,}")
FENCE = re.compile(r"^(`{3,}|~{3,})(.*)$")

SEED_CALLS = {
    "random.seed": "a",
    "random.Random": "x",
    "numpy.random.seed": "seed",
    "numpy.random.default_rng": "seed",
    "torch.manual_seed": "seed",
    "tensorflow.random.set_seed": "seed",
}


def is_document(path: PurePosixPath) -> bool:
    if len(path.parts) == 1:
        return path.stem in DOC_STEMS and path.suffix in DOC_SUFFIXES | {""}
    return path.parts[0] == "docs" and path.suffix in DOC_SUFFIXES


def documentation_checks(content: str, *, rst: bool) -> set[str]:
    found = set()
    lines = content.splitlines()
    underline = RST_UNDERLINE if rst else MD_UNDERLINE
    section = ""
    fence = ""
    for index, raw in enumerate(lines):
        line = raw.strip()
        marker = None if rst else FENCE.fullmatch(line)
        if marker:
            delimiter, tail = marker.groups()
            if not fence:
                fence = delimiter
            elif delimiter[0] == fence[0] and len(delimiter) >= len(fence) and not tail.strip():
                fence = ""
            continue
        heading = None if rst else MD_HEADING.fullmatch(line)
        next_line = lines[index + 1].strip() if index + 1 < len(lines) else ""
        underlined = underline.fullmatch(next_line) and (not rst or len(next_line) >= len(line))
        if not fence and (heading or (line and underlined)):
            section = SECTION_HEADINGS.get((heading[1] if heading else line).casefold(), "")
            continue
        if not fence and section and re.search(r"[a-z0-9]", line, re.IGNORECASE):
            found.add(section)
        command = re.sub(r"^(?:\$|PS>)\s+", "", line, flags=re.IGNORECASE)
        if ENV_COMMAND.match(command):
            found.add("environment.instructions")
        if SETUP_COMMAND.match(command):
            found.add("execution.setup")
        if EXECUTION_COMMAND.match(command):
            found.add("execution.run")
    return found


def pyproject_checks(files: RepositoryFiles, relative: str) -> set[str]:
    content = files.read_utf8(relative)
    try:
        config = tomllib.loads(content)
    except (ValueError, OverflowError, RecursionError) as exc:
        raise ScanError(f"Malformed TOML in {relative!r}.") from exc

    def table(parent: dict, key: str) -> dict:
        value = parent.get(key)
        return value if isinstance(value, dict) else {}

    project = table(config, "project")
    poetry_dependencies = table(table(table(config, "tool"), "poetry"), "dependencies")
    checks = set()
    for version in (project.get("requires-python"), poetry_dependencies.get("python")):
        if isinstance(version, str) and version.strip():
            checks.add("environment.python_version")
    declared = project.get("dependencies")
    if (isinstance(declared, list) and all(isinstance(item, str) for item in declared)) or (
        poetry_dependencies.keys() - {"python"}
    ):
        checks.add("dependencies.declaration")
    return checks


def requirements_checks(content: str) -> set[str]:
    lines = [re.split(r"(?:^|\s)#", line, maxsplit=1)[0].strip() for line in content.splitlines()]
    entries = [line for line in lines if line]
    if not any(DECLARATION.match(line) for line in entries):
        return set()
    checks = {"dependencies.declaration"}
    if all(PIN.fullmatch(line) for line in entries):
        checks.add("dependencies.pinned_requirements")
    return checks


def callable_name(node: ast.expr, imports: dict[str, str]) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name) and node.id in imports:
        parts.append(imports[node.id])
        return ".".join(reversed(parts))
    return ""


def has_seed(files: RepositoryFiles, relative: str) -> bool:
    source = files.read(relative)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            warnings.simplefilter("ignore", DeprecationWarning)
            tree = ast.parse(source)
    except (
        SyntaxError,
        UnicodeError,
        ValueError,
        OverflowError,
        RecursionError,
        MemoryError,
    ) as exc:
        raise ScanError(f"Cannot parse Python source in {relative!r}.") from exc

    imports = {}
    calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                root = item.name.split(".", 1)[0]
                imports[item.asname or root] = item.name if item.asname else root
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for item in node.names:
                imports[item.asname or item.name] = f"{node.module}.{item.name}"
        elif isinstance(node, ast.Call):
            calls.append(node)

    for call in calls:
        seed_keyword = SEED_CALLS.get(callable_name(call.func, imports))
        if seed_keyword:
            value = (
                call.args[0]
                if call.args
                else next(
                    (keyword.value for keyword in call.keywords if keyword.arg == seed_keyword),
                    None,
                )
            )
            if isinstance(value, ast.UnaryOp) and isinstance(value.op, (ast.UAdd, ast.USub)):
                value = value.operand
            if isinstance(value, ast.Constant) and type(value.value) is int:
                return True
    return False


def collect_evidence(files: RepositoryFiles) -> dict[str, list[str]]:
    evidence = defaultdict(list)
    pinned = []
    requirements_count = 0
    for relative, size in sorted(files.sizes.items()):
        path = PurePosixPath(relative.casefold())
        name = path.as_posix()
        found = set()
        if name == "pyproject.toml":
            found.update(pyproject_checks(files, relative))
        if name == ".python-version" and PYTHON_VERSION.fullmatch(
            files.read_utf8(relative).strip()
        ):
            found.add("environment.python_version")
        if name in ENVIRONMENT_FILES and size:
            found.add("environment.configuration")
        if name in LOCK_FILES and size:
            found.add("dependencies.lock_file")
        if (
            path.parent == PurePosixPath(".")
            and (
                path.name == "requirements.txt" or re.fullmatch(r"requirements-.+\.txt", path.name)
            )
        ) or (path.parent == PurePosixPath("requirements") and path.suffix == ".txt"):
            requirements_count += 1
            requirements = requirements_checks(files.read_utf8(relative))
            if "dependencies.pinned_requirements" in requirements:
                pinned.append(relative)
            if "dependencies.declaration" in requirements:
                found.add("dependencies.declaration")
        if is_document(path):
            found.update(documentation_checks(files.read_utf8(relative), rst=path.suffix == ".rst"))
        if path.suffix == ".py":
            if size and (path.stem.startswith("test_") or path.stem.endswith("_test")):
                found.add("testing.test_files")
            if has_seed(files, relative):
                found.add("determinism.seed")
        if size and (
            name in CI_FILES
            or (
                path.parent == PurePosixPath(".github/workflows")
                and path.suffix in {".yml", ".yaml"}
            )
        ):
            found.add("testing.ci")
        for check in found:
            evidence[check].append(relative)
    if pinned and len(pinned) == requirements_count:
        evidence["dependencies.pinned_requirements"] = pinned
    return evidence
