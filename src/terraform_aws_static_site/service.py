"""Service layer: validation runs, findings, history, comparison, SARIF.

A run = core validator checks + extra policy rules, scored and stored in
SQLite so I can answer "did this change make the stack less safe than last
week?" with a diff instead of a vibe.
"""
from __future__ import annotations
import logging, time
from pathlib import Path
from .errors import NotFoundError, ValidationError
from .logging_setup import log_event
from .rules import scan_text, sort_findings
from .storage import HistoryRepository
from .validator import extract_blocks, load_blocks, validate

def paginate(items: list, *, limit: int = 20, offset: int = 0, max_limit: int = 100) -> dict:
    from .errors import ValidationError
    if limit < 1 or limit > max_limit:
        raise ValidationError(f"limit must be between 1 and {max_limit}")
    if offset < 0:
        raise ValidationError("offset must be >= 0")
    page = items[offset:offset + limit]
    return {"items": page, "total": len(items), "limit": limit, "offset": offset,
            "has_more": offset + len(page) < len(items)}

logger = logging.getLogger("terraform_aws_static_site")

class ValidationService:
    def __init__(self, repository: HistoryRepository | None = None,
                 default_dir: str | Path | None = None):
        self.repo = repository or HistoryRepository(":memory:")
        self.default_dir = Path(default_dir) if default_dir else \
            Path(__file__).resolve().parents[2] / "terraform"

    def health(self) -> dict:
        return {"status": "ok", "default_dir": str(self.default_dir),
                "runs": self.repo.count(kind="validation")}

    def _run(self, blocks, texts: dict[str, str], label: str) -> dict:
        started = time.perf_counter()
        report = validate(blocks)
        findings = []
        for source, text in texts.items():
            findings.extend(scan_text(text, source, include_absence=False))
        # Absence rules judge the whole stack, not one file at a time.
        combined = "\n".join(texts.values())
        findings.extend(f for f in scan_text(combined, label)
                        if f.rule in ("no-access-logs", "no-lifecycle"))
        findings = sort_findings(findings)
        checks = [{"label": label_, "passed": label_ not in report.failures}
                  for label_ in report.checks]
        score = round(100 * report.passed / len(report.checks)) if report.checks else 0
        # Findings drag the score down: a passing stack with a hardcoded key
        # is not a 100.
        penalty = sum({"critical": 25, "high": 10, "medium": 4, "low": 1}[f.severity]
                      for f in findings)
        result = {"label": label, "ok": report.ok and not any(
                      f.severity in ("critical", "high") for f in findings),
                  "checks_passed": report.passed, "checks_total": len(report.checks),
                  "failures": report.failures, "checks": checks,
                  "findings": [f.as_dict() for f in findings],
                  "score": max(0, score - penalty),
                  "blocks": len(blocks),
                  "resources": sum(1 for b in blocks if b.kind == "resource"),
                  "duration_ms": round((time.perf_counter() - started) * 1000, 2)}
        record = self.repo.record("validation", result,
                                  status="ok" if result["ok"] else "failed", label=label)
        result["run_id"] = record["id"]
        log_event(logger, "validation_run", label=label, ok=result["ok"],
                  score=result["score"], findings=len(findings))
        return result

    def validate_directory(self, directory=None, label=None) -> dict:
        directory = Path(directory) if directory else self.default_dir
        if not directory.is_dir():
            raise ValidationError(f"terraform directory not found: {directory}")
        texts = {p.name: p.read_text(encoding="utf-8")
                 for p in sorted(directory.glob("*.tf"))}
        if not texts:
            raise ValidationError(f"no .tf files in {directory}")
        return self._run(load_blocks(directory), texts, label or str(directory))

    def validate_text(self, text: str, label: str = "submitted-text") -> dict:
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("text must be non-empty Terraform source")
        if len(text) > 500_000:
            raise ValidationError("text exceeds 500k characters")
        try:
            blocks = extract_blocks(text, label)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        return self._run(blocks, {label: text}, label)

    def inventory(self, directory=None, *, kind=None, query=None, limit=20, offset=0) -> dict:
        directory = Path(directory) if directory else self.default_dir
        if not directory.is_dir():
            raise ValidationError(f"terraform directory not found: {directory}")
        rows = []
        for block in load_blocks(directory):
            if kind and block.kind != kind:
                continue
            name = f"{block.type}.{block.name}" if block.name else block.type
            if query and query.lower() not in name.lower():
                continue
            rows.append({"kind": block.kind, "type": block.type, "name": block.name,
                         "address": name, "source": block.source})
        return paginate(rows, limit=limit, offset=offset)

    def history(self, *, status=None, query=None, limit=20, offset=0) -> dict:
        page = self.repo.list(kind="validation", status=status, query=query,
                              limit=limit, offset=offset)
        for item in page["items"]:
            payload = item["payload"]
            item["summary"] = {"label": payload.get("label"), "ok": payload.get("ok"),
                               "score": payload.get("score"),
                               "checks": f"{payload.get('checks_passed')}/{payload.get('checks_total')}",
                               "findings": len(payload.get("findings", []))}
        return page

    def get_run(self, run_id: int) -> dict:
        record = self.repo.get(run_id)
        if record["kind"] != "validation":
            raise NotFoundError(f"no validation run {run_id}")
        return {"run_id": record["id"], "created_at": record["created_at"], **record["payload"]}

    def compare(self, older_id: int, newer_id: int) -> dict:
        older, newer = self.get_run(older_id), self.get_run(newer_id)
        old_fail, new_fail = set(older["failures"]), set(newer["failures"])
        old_find = {f["rule"] for f in older["findings"]}
        new_find = {f["rule"] for f in newer["findings"]}
        return {"older": older_id, "newer": newer_id,
                "score_delta": newer["score"] - older["score"],
                "new_failures": sorted(new_fail - old_fail),
                "resolved_failures": sorted(old_fail - new_fail),
                "new_findings": sorted(new_find - old_find),
                "resolved_findings": sorted(old_find - new_find)}

    def sarif(self, run_id: int) -> dict:
        """SARIF 2.1.0 export so findings can land in code-scanning UIs."""
        run = self.get_run(run_id)
        level = {"critical": "error", "high": "error", "medium": "warning", "low": "note"}
        results = []
        for failure in run["failures"]:
            results.append({"ruleId": "core-check", "level": "error",
                            "message": {"text": f"Failed check: {failure}"}})
        for finding in run["findings"]:
            results.append({"ruleId": finding["rule"], "level": level[finding["severity"]],
                            "message": {"text": f"{finding['message']}. {finding['remediation']}"},
                            "locations": [{"physicalLocation": {"artifactLocation":
                                            {"uri": finding["source"] or "terraform"}}}]})
        return {"version": "2.1.0",
                "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
                "runs": [{"tool": {"driver": {"name": "terraform-aws-static-site-validator",
                                               "version": "0.2.0"}},
                          "results": results}]}

    def metrics(self) -> dict:
        history = self.repo.stats()
        latest = self.repo.list(kind="validation", limit=1)["items"]
        return {"runs": history["total"], "by_status": history["by_status"],
                "latest_score": latest[0]["payload"].get("score") if latest else None}
