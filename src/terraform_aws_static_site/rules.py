"""Extra policy rules layered over the core validator.

The core validator pins the secure defaults of *this* stack. These rules
scan any Terraform text for the mistakes that leak credentials or money:
hardcoded keys, wildcard actions, force-destroy, plain-HTTP origins and
cost traps. Each finding carries severity, category and remediation so a
report is actionable without me in the room.
"""
from __future__ import annotations
import re
from dataclasses import dataclass

@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str  # critical | high | medium | low
    category: str  # security | cost | reliability
    message: str
    remediation: str
    source: str = ""

    def as_dict(self) -> dict:
        return {"rule": self.rule, "severity": self.severity, "category": self.category,
                "message": self.message, "remediation": self.remediation, "source": self.source}

_RULES = [
    ("hardcoded-access-key", "critical", "security",
     re.compile(r"access_key\s*=\s*\"[^\"]+\""),
     "Hardcoded AWS access key in Terraform",
     "Remove the key, rotate it, and use environment credentials or an IAM role."),
    ("hardcoded-secret-key", "critical", "security",
     re.compile(r"secret_key\s*=\s*\"[^\"]+\""),
     "Hardcoded AWS secret key in Terraform",
     "Remove the secret, rotate it, and use environment credentials or an IAM role."),
    ("aws-key-id-literal", "critical", "security",
     re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
     "Literal AWS access key id (AKIA...) in source",
     "Treat as compromised: deactivate the key and purge it from history."),
    ("wildcard-action", "high", "security",
     re.compile(r"Action\s*=\s*\"(?:\*|s3:\*)\""),
     "Wildcard IAM action grants every permission in scope",
     "Scope Action to the exact operations needed, e.g. s3:GetObject."),
    ("force-destroy", "high", "reliability",
     re.compile(r"force_destroy\s*=\s*true"),
     "force_destroy lets Terraform delete a non-empty bucket",
     "Set force_destroy = false so content must be removed deliberately."),
    ("public-acl", "critical", "security",
     re.compile(r"acl\s*=\s*\"public"),
     "Public ACL exposes bucket objects to the internet",
     "Remove the ACL; serve through CloudFront with Origin Access Control."),
    ("http-origin", "medium", "security",
     re.compile(r"origin_protocol_policy\s*=\s*\"http-only\""),
     "CloudFront origin fetched over plain HTTP",
     "Use https-only (or match-viewer with redirect-to-https) for origins."),
    ("price-class-all", "low", "cost",
     re.compile(r"price_class\s*=\s*\"PriceClass_All\""),
     "PriceClass_All pays for every edge location worldwide",
     "PriceClass_100/200 is usually enough; widen only with traffic data."),
    ("deletion-protection-off", "medium", "reliability",
     re.compile(r"deletion_protection\s*=\s*false"),
     "Deletion protection explicitly disabled",
     "Enable deletion protection on stateful resources."),
    ("unencrypted-ebs", "medium", "security",
     re.compile(r"encrypted\s*=\s*false"),
     "Storage encryption explicitly disabled",
     "Enable encryption at rest; it is free on EBS/S3."),
]

def scan_text(text: str, source: str = "", *, include_absence: bool = True) -> list[Finding]:
    findings = []
    for rule, severity, category, pattern, message, remediation in _RULES:
        if pattern.search(text):
            findings.append(Finding(rule, severity, category, message, remediation, source))
    # Absence rules: only meaningful for a distribution/bucket stack.
    if include_absence and "aws_cloudfront_distribution" in text and "logging_config" not in text:
        findings.append(Finding("no-access-logs", "low", "reliability",
            "CloudFront distribution has no access logging",
            "Enable logging_config to a private log bucket for forensics.", source))
    if include_absence and "aws_s3_bucket" in text and "aws_s3_bucket_lifecycle_configuration" not in text:
        findings.append(Finding("no-lifecycle", "low", "cost",
            "Bucket has no lifecycle configuration; old versions accumulate forever",
            "Add a lifecycle rule expiring noncurrent versions.", source))
    return findings

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

def sort_findings(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: (SEVERITY_ORDER[f.severity], f.rule))
