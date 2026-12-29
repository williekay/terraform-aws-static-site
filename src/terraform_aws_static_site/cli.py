"""CLI. Bare positional directory keeps the original behaviour:

    python -m terraform_aws_static_site [terraform-dir]
    python -m terraform_aws_static_site validate|serve|history|inventory|export
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .validator import validate_directory

COMMANDS = {"validate", "serve", "history", "inventory", "export", "compare"}

def _service():
    from .config import Settings
    from .service import ValidationService
    from .storage import HistoryRepository
    settings = Settings.from_env()
    return ValidationService(HistoryRepository(settings.db_path)), settings

def _plain(directory: Path) -> int:
    report = validate_directory(directory)
    for label in report.checks:
        print(f"[{'FAIL' if label in report.failures else 'ok  '}] {label}")
    print(f"\n{report.passed}/{len(report.checks)} checks passed")
    return 0 if report.ok else 1

def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] not in COMMANDS:
        directory = Path(args[0]) if args else Path(__file__).resolve().parents[2] / "terraform"
        return _plain(directory)
    parser = argparse.ArgumentParser(prog="terraform-aws-static-site")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate"); p.add_argument("directory", nargs="?")
    p.add_argument("--label", default=None)
    p = sub.add_parser("serve"); p.add_argument("--host", default=None)
    p.add_argument("--port", type=int, default=None)
    p = sub.add_parser("history"); p.add_argument("--status", default=None)
    p.add_argument("--limit", type=int, default=20); p.add_argument("--offset", type=int, default=0)
    p = sub.add_parser("inventory"); p.add_argument("--kind", default=None)
    p.add_argument("--q", default=None); p.add_argument("--limit", type=int, default=50)
    p = sub.add_parser("export"); p.add_argument("run_id", type=int)
    p = sub.add_parser("compare"); p.add_argument("older", type=int); p.add_argument("newer", type=int)
    ns = parser.parse_args(args)
    service, settings = _service()
    if ns.command == "serve":
        from .api import serve
        from .logging_setup import configure_logging
        configure_logging(settings.log_level)
        serve(service, ns.host or settings.host, ns.port or settings.port)
        return 0
    if ns.command == "validate":
        result = service.validate_directory(ns.directory, label=ns.label)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if ns.command == "history":
        print(json.dumps(service.history(status=ns.status, limit=ns.limit, offset=ns.offset), indent=2))
    elif ns.command == "inventory":
        print(json.dumps(service.inventory(kind=ns.kind, query=ns.q, limit=ns.limit), indent=2))
    elif ns.command == "export":
        print(json.dumps(service.sarif(ns.run_id), indent=2))
    elif ns.command == "compare":
        print(json.dumps(service.compare(ns.older, ns.newer), indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
