import hashlib
from pathlib import Path

from sample import sample


def test_input_and_sample():
    data = Path(__file__).with_name("numbers.txt")
    normalized = data.read_text(encoding="utf-8").encode("utf-8")
    assert hashlib.sha256(normalized).hexdigest() == (
        "d427caeb7e861bafef99b1e2dfc0db498f8e6e57686d531e3a26e294ddcc0efe"
    )
    assert sample(data) == 8
