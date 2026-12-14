"""Fixed scoring rubric and text presentation."""

from dataclasses import dataclass
from pathlib import Path

from .checks import collect_evidence
from .files import RepositoryFiles

SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class Check:
    id: str
    label: str
    points: int
    recommendation: str
    score_group: str | None = None


RUBRIC = {
    "Environment": (
        Check(
            "environment.python_version",
            "Declared Python version",
            10,
            "Declare the supported Python version in pyproject.toml or .python-version.",
        ),
        Check(
            "environment.configuration",
            "Environment configuration",
            10,
            "Add an environment manifest such as environment.yml or a Dockerfile.",
            "environment.definition",
        ),
        Check(
            "environment.instructions",
            "Environment instructions",
            10,
            "Document how to create or activate the Python environment.",
            "environment.definition",
        ),
    ),
    "Dependencies": (
        Check(
            "dependencies.declaration",
            "Dependency declaration",
            15,
            "Declare project dependencies in pyproject.toml or a requirements file.",
        ),
        Check(
            "dependencies.lock_file",
            "Recognized lock file",
            10,
            "Generate and commit a lock file for the project's package manager.",
            "dependencies.resolution",
        ),
        Check(
            "dependencies.pinned_requirements",
            "Fully pinned requirements",
            10,
            "Pin each requirement to an exact version in every requirements file.",
            "dependencies.resolution",
        ),
    ),
    "Execution": (
        Check(
            "execution.setup",
            "Documented setup",
            10,
            "Show a setup command such as python -m pip install -r requirements.txt.",
        ),
        Check(
            "execution.run",
            "Documented execution",
            10,
            "Show a command that runs the project, such as python -m package.",
        ),
    ),
    "Testing": (
        Check(
            "testing.test_files",
            "Test files",
            10,
            "Add Python tests with a test_*.py or *_test.py filename.",
        ),
        Check("testing.ci", "CI configuration", 5, "Add a CI workflow that runs the test suite."),
    ),
    "Determinism": (
        Check(
            "determinism.seed",
            "Explicit random seed",
            5,
            "Set an explicit seed where the project uses randomness.",
        ),
        Check(
            "determinism.policy",
            "Documented randomness policy",
            5,
            "Describe seed handling and any nondeterministic steps in the documentation.",
        ),
    ),
    "Data and Artifacts": (
        Check(
            "data.sources",
            "Documented data sources",
            4,
            "Document where each input dataset comes from and how to obtain it.",
        ),
        Check(
            "data.outputs",
            "Documented output artifacts",
            3,
            "List the expected output files and where the workflow writes them.",
        ),
        Check(
            "data.integrity",
            "Documented integrity verification",
            3,
            "Document how to verify input or output integrity using checksums or signatures.",
        ),
    ),
}


def scan(path: Path) -> dict:
    evidence = collect_evidence(RepositoryFiles(path))
    categories = []
    results = []
    for category, checks in RUBRIC.items():
        groups = {check.score_group or check.id: check.points for check in checks}
        awarded_groups = set()
        total = 0
        for check in checks:
            paths = evidence.get(check.id, [])
            group = check.score_group or check.id
            awarded = check.points if paths and group not in awarded_groups else 0
            if awarded:
                awarded_groups.add(group)
                total += awarded
            results.append(
                {
                    "id": check.id,
                    "category": category,
                    "label": check.label,
                    "status": "pass" if paths else "missing",
                    "awarded_points": awarded,
                    "max_points": check.points,
                    "score_group": check.score_group,
                    "evidence_paths": paths,
                    "recommendation": (
                        "Keep this evidence current when the project changes."
                        if paths
                        else check.recommendation
                    ),
                }
            )
        categories.append(
            {
                "category": category,
                "awarded_points": total,
                "max_points": sum(groups.values()),
            }
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "overall_score": sum(category["awarded_points"] for category in categories),
        "max_score": sum(category["max_points"] for category in categories),
        "categories": categories,
        "checks": results,
    }


def format_text(report: dict) -> str:
    lines = [f"ReproCheck readiness score: {report['overall_score']}/{report['max_score']}"]
    satisfied_groups = {
        check["score_group"]
        for check in report["checks"]
        if check["score_group"] is not None and check["awarded_points"]
    }
    for category in report["categories"]:
        name = category["category"]
        lines.extend(["", f"{name} ({category['awarded_points']}/{category['max_points']})"])
        for check in report["checks"]:
            if check["category"] != name:
                continue
            status = "PASS" if check["status"] == "pass" else "MISSING"
            points = f"{check['awarded_points']}/{check['max_points']}"
            group = check["score_group"]
            shared = ", shared award" if group else ""
            lines.append(f"  {status:<7} {check['label']} ({points}{shared}) [{check['id']}]")
            if check["evidence_paths"]:
                paths = ", ".join(repr(path) for path in check["evidence_paths"])
                lines.append(f"          Evidence: {paths}")
            action = (
                "Optional"
                if check["status"] == "missing" and group is not None and group in satisfied_groups
                else "Recommendation"
            )
            lines.append(f"          {action}: {check['recommendation']}")
    lines.extend(["", "Static evidence only. The score does not verify reproducibility."])
    return "\n".join(lines) + "\n"
