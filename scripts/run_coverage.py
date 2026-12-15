"""Run the unit tests and measure line coverage with the stdlib only.

Executable lines come from compiled code objects under src/. Executed
lines come from sys.settrace. This avoids a third-party coverage
dependency while still reporting a measured number.
"""

import argparse
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / "tests"))


def executable_lines(path):
    code = compile(path.read_text(encoding="utf-8"), str(path), "exec")
    lines = set()
    stack = [code]
    while stack:
        current = stack.pop()
        for _, _, lineno in current.co_lines():
            if lineno is not None:
                lines.add(lineno)
        stack.extend(
            const for const in current.co_consts if hasattr(const, "co_lines")
        )
    return lines


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fail-under", type=float, default=0)
    args = parser.parse_args()

    source_files = sorted(SRC.rglob("*.py"))
    executable = {str(path): executable_lines(path) for path in source_files}
    executed = {name: set() for name in executable}

    def tracer(frame, event, arg):
        filename = frame.f_code.co_filename
        if event == "line" and filename in executed:
            executed[filename].add(frame.f_lineno)
        return tracer

    sys.settrace(tracer)
    try:
        suite = unittest.TestLoader().discover(str(ROOT / "tests"))
        result = unittest.TextTestRunner(verbosity=1).run(suite)
    finally:
        sys.settrace(None)

    total = sum(len(lines) for lines in executable.values())
    covered = sum(
        len(executed[name] & lines) for name, lines in executable.items()
    )
    print()
    for name in sorted(executable):
        lines = executable[name]
        hit = len(executed[name] & lines)
        percent = 100.0 * hit / len(lines) if lines else 100.0
        print(f"{Path(name).relative_to(ROOT)}: {hit}/{len(lines)} "
              f"({percent:.1f}%)")
    percent = 100.0 * covered / total if total else 100.0
    print(f"TOTAL line coverage: {covered}/{total} ({percent:.1f}%)")
    print(f"Tests run: {result.testsRun}, "
          f"failures: {len(result.failures)}, errors: {len(result.errors)}")

    if not result.wasSuccessful():
        return 1
    if percent < args.fail_under:
        print(f"coverage {percent:.1f}% is under the {args.fail_under}% floor")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
