# ReproCheck

ReproCheck is a Python 3.12+ command-line tool that scores the static evidence available to someone trying to reproduce a Python project. It scans local files without running project code or accessing the network. The runtime uses only the Python standard library.

## Installation and use

Install from the repository root in a Python 3.12+ environment.

```sh
python -m pip install .
reprocheck --help
reprocheck --version
reprocheck scan examples/synthetic
reprocheck scan examples/synthetic --format json
reprocheck scan examples/synthetic --format json --output report.json --min-score 90
```

The [synthetic example](examples/synthetic/README.md) scores **100/100** and demonstrates every scoring criterion. `--output` writes UTF-8 to the specified local file and replaces it atomically on success. On POSIX, the temporary file is created with at most owner read and write permissions (`0600` before the process umask). The report keeps those permissions when it replaces the destination. Without `--output`, the report goes to standard output. Text output preserves characters supported by the stream encoding and escapes unsupported characters.

The exit status is `0` for a completed scan at or above the requested threshold (or with no threshold), `1` for a completed scan below the threshold, and `2` for invalid arguments or a scan or output failure. A below-threshold scan still emits its report.

## Scoring and detection rules

Each scoring criterion awards all its points when supported by evidence. Environment configuration and instructions share one 10-point award, as do recognized lock files and pinned requirements. Either member earns the full award. If both pass, configuration or the lock file receives the points. The text report labels a missing check `Optional` when its alternative already earned the shared award. The two shared awards account for the difference between the 15 reported checks and 13 scoring criteria.

| Category | Points | Check and evidence |
| --- | ---: | --- |
| Environment (20) | 10 | **Declared Python version**. A nonblank string at `project.requires-python` or `tool.poetry.dependencies.python` in root `pyproject.toml`, or a root `.python-version` containing one `major.minor` or `major.minor.patch` number. |
| | 10 shared | **Environment configuration**. A nonempty root `environment.yml`, `environment.yaml`, `Pipfile`, `tox.ini`, `Dockerfile`, or `.devcontainer/devcontainer.json`. |
| | 10 shared | **Environment instructions**. An `Environment`, `Python environment`, or `Virtual environment` documentation section with a body, or a line starting with a recognized environment command. Recognized commands are `python -m venv`, `uv venv`, `conda env create`, `conda create`, `conda activate`, `poetry env use`, `source PATH/bin/activate`, and an unquoted relative PowerShell path ending in `Scripts/Activate.ps1`. PowerShell paths support either separator and an optional `./` or `.\` prefix. |
| Dependencies (25) | 15 | **Dependency declaration**. Root `pyproject.toml` has a `project.dependencies` array of strings (an empty array is an explicit declaration) or a `tool.poetry.dependencies` table with a key other than `python`. A supported requirements file also qualifies if at least one line starts with a package name with optional extras and ends there or continues with a version operator, marker, or `@` reference. |
| | 10 shared | **Recognized lock file**. A nonempty root `uv.lock`, `poetry.lock`, `Pipfile.lock`, `pdm.lock`, `pylock.toml`, or `conda-lock.yml`. |
| | 10 shared | **Fully pinned requirements**. At least one supported requirements file exists and every such file contains at least one entry. Every entry must be a name with optional extras, `==`, and a literal version beginning with a digit. Blank lines and comments are ignored. Markers, hashes, wildcards, URLs, includes, continuation lines, and options prevent this check from passing. |
| Execution (20) | 10 | **Documented setup**. A documentation line starts with a recognized environment command, `pip install`, `pip3 install`, `python -m pip install`, `uv sync`, `uv pip install`, `poetry install`, `pipenv install`, or `pipenv sync`. |
| | 10 | **Documented execution**. A documentation line invokes a `.py` script or `-m MODULE` with Python, optionally prefixed by `uv run` or `poetry run`. Modules rooted at `pip`, `venv`, `pytest`, `ensurepip`, or `build` are excluded. |
| Testing (15) | 10 | **Test files**. A nonempty regular `test_*.py` or `*_test.py` anywhere in scope. |
| | 5 | **CI configuration**. A nonempty `.github/workflows/*.yml` or `*.yaml`, `.gitlab-ci.yml`, `azure-pipelines.yml`, or `.circleci/config.yml` at the indicated location relative to the root. |
| Determinism (10) | 5 | **Explicit random seed**. A Python AST call to `random.seed`, `random.Random`, `numpy.random.seed`, `numpy.random.default_rng`, `torch.manual_seed`, or `tensorflow.random.set_seed` through an absolute import or import alias. The first positional argument or the applicable keyword (`a`, `x`, or `seed`) must be a literal integer, optionally signed. |
| | 5 | **Documented randomness policy**. A section named `Determinism`, `Randomness`, `Random seeds`, or `Randomness policy` with a body. |
| Data and Artifacts (10) | 4 | **Documented data sources**. A `Data sources`, `Input data`, or `Datasets` section with a body. |
| | 3 | **Documented output artifacts**. An `Outputs`, `Output artifacts`, or `Generated artifacts` section with a body. |
| | 3 | **Documented integrity verification**. A `Data integrity`, `Artifact integrity`, `Integrity verification`, or `Checksums` section with a body. |

Paths match case-insensitively. The supported requirements files are root `requirements.txt`, root `requirements-*.txt`, and direct `requirements/*.txt`. A line beginning with `#` or an inline `#` preceded by whitespace starts a requirements comment.

Documentation includes root files with the stems `README`, `CONTRIBUTING`, `REPRODUCIBILITY`, `REPRODUCTION`, `INSTALL`, `USAGE`, or `DATA` and an optional `.md`, `.rst`, or `.txt` extension. Files with those extensions anywhere under `docs/` also qualify. Section names match case-insensitively. Markdown rules apply to `.md`, `.txt`, and extensionless documents, with `#` headings, `=` or `-` underlines, and backtick or tilde code fences. In `.rst` files, supported underlines use a repeated `=`, `~`, `^`, `"`, backtick, `:`, `#`, `*`, `+`, or `-` and must be at least as long as the title. At least one body line before the next heading must contain a Latin letter or digit outside Markdown fenced code. Commands can appear inside or outside Markdown fences, must start their line after indentation and an optional `$` or `PS>` prompt, and recognize `python`, `python3`, `python3.N`, and `py` as Python executables.

JSON schema `1.0` includes the overall score and maximum, per-category totals, and all checks in rubric order. Each check has an ID, category, label, `pass` or `missing` status, awarded and maximum points, shared scoring group (or `null`), sorted relative evidence paths with `/` separators, and a recommendation. Category maxima count each shared group once. Reports omit timestamps, machine-specific absolute paths, and file contents. Evidence paths are repository filenames, so review them before sharing a report publicly.

## Scope and limitations

- Missing evidence is not proof of non-reproducibility. The score is not a probability or guarantee. A named lock file or CI workflow can be stale, a seed can appear in dead code, test filenames can be misleading, and a relevant heading can contain unhelpful text. The scanner does not validate package versions, resolve dependencies, verify hashes, run tests, or follow any documented links.
- Equivalent evidence can be missed. Examples include custom manifest names, notebook cells, computed seeds, dynamic imports, prose-only setup or execution, localized headings, and CLI entry points documented without a Python invocation. Import matching is syntactic and does not track scopes or assignments. Data and randomness checks use the same rubric for all projects.
- The scan skips links and Windows reparse points, special files, nested virtual environments marked by `pyvenv.cfg`, and these names at any depth: `.git`, `.hg`, `.svn`, `.venv`, `venv`, `env`, `.env`, `.tox`, `.nox`, `__pycache__`, `.cache`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.hypothesis`, `.ipynb_checkpoints`, `.uv-cache`, `build`, `dist`, `site-packages`, `node_modules`, `vendor`, `__pypackages__`, `.eggs`, `htmlcov`, and names ending in `.egg-info` or `.dist-info`. Use a stable checkout on local storage and a scan path whose components are real directories. Windows UNC and device-prefixed paths are rejected.
- Traversal allows 20,000 encountered directory entries and 32 directory levels below the root. Content reads are limited to 512 KiB per file and 32 MiB in total. Recognized documentation, requirements, and root Python/TOML metadata are read as UTF-8 with an optional BOM. Python files are parsed with standard Python source encoding rules. Limit breaches, inaccessible entries, invalid encodings, malformed root TOML, and Python syntax the host interpreter cannot parse fail the scan with exit `2`. File-presence checks use metadata and do not parse the file contents.

## Development

```sh
python -m venv .venv
python -m pip install ".[dev]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m pip check
python -m build
```

Activate `.venv` before installing development dependencies, or use its Python interpreter directly. CI covers Python 3.12 and 3.13 on Windows and Ubuntu. ReproCheck is available under the [MIT License](LICENSE).
