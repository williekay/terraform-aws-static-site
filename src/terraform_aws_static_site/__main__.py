"""CLI: python -m terraform_aws_static_site [terraform-dir]"""

import sys
from pathlib import Path

from .validator import validate_directory


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    directory = Path(args[0]) if args else Path(__file__).resolve().parents[2] / "terraform"
    report = validate_directory(directory)
    for label in report.checks:
        mark = "FAIL" if label in report.failures else "ok  "
        print(f"[{mark}] {label}")
    print(f"\n{report.passed}/{len(report.checks)} checks passed")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
