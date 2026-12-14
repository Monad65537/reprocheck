# Seeded sample

## Environment

Use Python 3.12 and create a local virtual environment before installing the test dependency.

```sh
python -m venv .venv
```

## Setup

From this directory, using the virtual environment's interpreter, install the test dependency.

```sh
python -m pip install -r requirements.txt
```

## Run

```sh
python sample.py
```

## Randomness policy

The script samples one value with a local generator seeded with `42`. Use the declared Python version when comparing results.

## Data sources

`numbers.txt` contains three synthetic inputs created for this example.

## Output artifacts

The script writes the sampled number to `results/sample.txt`.

## Integrity verification

Run `python -m pytest` to verify the SHA-256 checksum of `numbers.txt` after newline normalization and check the expected seeded sample. The expected digest is `d427caeb7e861bafef99b1e2dfc0db498f8e6e57686d531e3a26e294ddcc0efe`.
