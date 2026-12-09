"""
Checks that the Python code quoted in a post exists, line by line and in this order, in one of the given sources.

    python tools/connect4_rl/check_quotes.py _posts/<post>.md <source.py or .ipynb> ...

Lines which mark an omission (`# ...`) and blank lines are skipped, and the indentation may differ.
"""

import json
import re
import sys
from pathlib import Path


def lines_of(path: Path) -> list[str]:
    text = path.read_text()
    if path.suffix == ".ipynb":
        text = "\n".join("".join(c["source"]) for c in json.loads(text)["cells"] if c["cell_type"] == "code")
    return [x.strip() for x in text.splitlines()]


def quoted_from(block: list[str], source: list[str]) -> bool:
    for start in (i for i, x in enumerate(source) if x == block[0]):
        rest = iter(source[start:])
        if all(line in rest for line in block):  # `in` consumes the iterator, so the order is checked as well
            return True
    return False


if __name__ == "__main__":
    post, sources = Path(sys.argv[1]).read_text(), {p: lines_of(Path(p)) for p in sys.argv[2:]}
    failed = 0
    for block in re.findall(r"^```python\n(.*?)^```", post, flags=re.S | re.M):
        code = [x.strip() for x in block.splitlines() if x.strip() and not x.strip().startswith("# ...")]
        found = [p for p, s in sources.items() if quoted_from(code, s)]
        failed += not found
        print(f"{len(code):3d} lines  {code[0][:60]:60s}  {', '.join(Path(p).name for p in found) or 'NOT FOUND'}")
    sys.exit(bool(failed))
