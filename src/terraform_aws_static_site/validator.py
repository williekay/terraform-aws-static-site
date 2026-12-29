"""Validate the Terraform in this repo without needing AWS or Terraform.

This is a deliberately small checker, not an HCL parser. It extracts
``resource``/``variable``/``output`` blocks by brace counting (ignoring braces
inside quoted strings and comments) and then asserts the secure defaults I
care about for a public static site: the bucket stays private, CloudFront is
the only reader, traffic is HTTPS-only with a modern TLS floor, and nothing
grants public access. It catches the regressions that actually hurt, like
someone flipping ``block_public_policy`` to false in a hurry.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

REQUIRED_RESOURCES = {
    "aws_s3_bucket",
    "aws_s3_bucket_public_access_block",
    "aws_s3_bucket_versioning",
    "aws_s3_bucket_server_side_encryption_configuration",
    "aws_cloudfront_origin_access_control",
    "aws_s3_bucket_policy",
    "aws_cloudfront_distribution",
    "aws_s3_bucket_ownership_controls",
    "aws_cloudfront_response_headers_policy",
}

PUBLIC_ACCESS_FLAGS = (
    "block_public_acls",
    "block_public_policy",
    "ignore_public_acls",
    "restrict_public_buckets",
)

_BLOCK_RE = re.compile(
    r'^(resource|variable|output|provider|terraform)\s*(?:"([^"]+)")?\s*(?:"([^"]+)")?\s*\{',
    re.MULTILINE,
)


@dataclass(frozen=True)
class Block:
    kind: str
    type: str
    name: str
    body: str
    source: str


@dataclass
class Report:
    checks: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures

    @property
    def passed(self) -> int:
        return len(self.checks) - len(self.failures)

    def check(self, condition: bool, label: str) -> bool:
        self.checks.append(label)
        if not condition:
            self.failures.append(label)
        return condition


def _strip_comments(text: str) -> str:
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or stripped.startswith("//"):
            continue
        lines.append(line)
    return "\n".join(lines)


def extract_blocks(text: str, source: str = "<text>") -> list[Block]:
    """Return top-level blocks with their raw bodies, brace-matched."""
    text = _strip_comments(text)
    blocks: list[Block] = []
    for match in _BLOCK_RE.finditer(text):
        depth = 1
        i = match.end()
        in_string = False
        escaped = False
        while i < len(text) and depth > 0:
            ch = text[i]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
            elif ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            i += 1
        if depth != 0:
            raise ValueError(f"unbalanced braces in {source} near {match.group(0)!r}")
        kind = match.group(1)
        blocks.append(
            Block(
                kind=kind,
                type=match.group(2) or "",
                name=match.group(3) or "",
                body=text[match.end() : i - 1],
                source=source,
            )
        )
    return blocks


def load_blocks(directory: str | Path) -> list[Block]:
    directory = Path(directory)
    blocks: list[Block] = []
    for path in sorted(directory.glob("*.tf")):
        blocks.extend(extract_blocks(path.read_text(encoding="utf-8"), path.name))
    return blocks


def _attr(body: str, name: str) -> str | None:
    match = re.search(rf"^\s*{re.escape(name)}\s*=\s*(.+)$", body, re.MULTILINE)
    return match.group(1).strip() if match else None


def validate(blocks: list[Block]) -> Report:
    report = Report()
    resources = [b for b in blocks if b.kind == "resource"]
    by_type: dict[str, list[Block]] = {}
    for block in resources:
        by_type.setdefault(block.type, []).append(block)
    all_text = "\n".join(b.body for b in blocks)

    for required in sorted(REQUIRED_RESOURCES):
        report.check(required in by_type, f"resource {required} is declared")

    for block in by_type.get("aws_s3_bucket_public_access_block", []):
        for flag in PUBLIC_ACCESS_FLAGS:
            report.check(
                _attr(block.body, flag) == "true",
                f"public access block {block.name!r} sets {flag} = true",
            )

    versioning = by_type.get("aws_s3_bucket_versioning", [])
    report.check(
        bool(versioning) and 'status = "Enabled"' in versioning[0].body,
        "bucket versioning is Enabled",
    )

    encryption = by_type.get("aws_s3_bucket_server_side_encryption_configuration", [])
    report.check(
        bool(encryption) and "sse_algorithm" in encryption[0].body,
        "default server-side encryption is configured",
    )

    oac = by_type.get("aws_cloudfront_origin_access_control", [])
    report.check(
        bool(oac) and _attr(oac[0].body, "signing_behavior") == '"always"',
        "origin access control always signs requests",
    )
    report.check(
        bool(oac) and _attr(oac[0].body, "signing_protocol") == '"sigv4"',
        "origin access control uses sigv4",
    )

    policy = by_type.get("aws_s3_bucket_policy", [])
    policy_body = policy[0].body if policy else ""
    report.check(
        '"cloudfront.amazonaws.com"' in policy_body,
        "bucket policy only allows the CloudFront service principal",
    )
    report.check("AWS:SourceArn" in policy_body, "bucket policy pins AWS:SourceArn")
    report.check(
        'Principal = "*"' not in policy_body and '"Principal": "*"' not in policy_body,
        "bucket policy has no wildcard principal",
    )

    dist = by_type.get("aws_cloudfront_distribution", [])
    dist_body = dist[0].body if dist else ""
    report.check(
        _attr(dist_body, "viewer_protocol_policy") == '"redirect-to-https"',
        "viewer protocol policy redirects HTTP to HTTPS",
    )
    report.check(
        _attr(dist_body, "minimum_protocol_version") == '"TLSv1.2_2021"',
        "minimum TLS version is TLSv1.2_2021",
    )
    report.check(
        _attr(dist_body, "default_root_object") == '"index.html"',
        "default root object is index.html",
    )
    report.check(
        "origin_access_control_id" in dist_body,
        "distribution origin uses origin access control",
    )
    report.check(
        _attr(dist_body, "compress") == "true",
        "distribution compresses responses",
    )
    report.check(
        "response_headers_policy_id" in dist_body,
        "distribution attaches a response headers policy",
    )

    ownership = by_type.get("aws_s3_bucket_ownership_controls", [])
    report.check(
        bool(ownership) and 'object_ownership = "BucketOwnerEnforced"' in ownership[0].body,
        "bucket ownership is BucketOwnerEnforced (ACLs disabled)",
    )

    headers = by_type.get("aws_cloudfront_response_headers_policy", [])
    headers_body = headers[0].body if headers else ""
    report.check(
        "strict_transport_security" in headers_body
        and "access_control_max_age_sec = 31536000" in headers_body,
        "HSTS header is set for one year",
    )
    report.check(
        'frame_option = "DENY"' in headers_body,
        "framing is denied (clickjacking protection)",
    )
    report.check(
        "content_type_options" in headers_body,
        "X-Content-Type-Options nosniff is set",
    )
    report.check(
        'referrer_policy = "strict-origin-when-cross-origin"' in headers_body,
        "referrer policy is strict-origin-when-cross-origin",
    )

    report.check(
        not re.search(r'acl\s*=\s*"public', all_text),
        "no resource grants a public ACL",
    )
    report.check(
        "0.0.0.0/0" not in all_text,
        "no rule opens ingress to 0.0.0.0/0",
    )

    # variable/output blocks carry one label, stored in .type.
    variables = {b.type for b in blocks if b.kind == "variable"}
    for name in ("bucket_name", "aws_region", "domain_name"):
        report.check(name in variables, f"variable {name} is declared")
    outputs = {b.type for b in blocks if b.kind == "output"}
    for name in ("cloudfront_domain_name", "site_bucket_name", "site_url"):
        report.check(name in outputs, f"output {name} is declared")

    return report


def validate_directory(directory: str | Path) -> Report:
    return validate(load_blocks(directory))
