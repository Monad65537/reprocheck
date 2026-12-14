import random
from pathlib import Path


def sample(data: Path) -> int:
    values = [int(line) for line in data.read_text(encoding="utf-8").splitlines()]
    return random.Random(42).choice(values)


if __name__ == "__main__":
    root = Path(__file__).parent
    result = root / "results" / "sample.txt"
    result.parent.mkdir(exist_ok=True)
    result.write_text(f"{sample(root / 'numbers.txt')}\n", encoding="utf-8")
