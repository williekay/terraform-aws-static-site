"""Offline demo: validate the shipped Terraform, then break it on purpose."""

from __future__ import annotations

import time
from pathlib import Path

from .validator import extract_blocks, load_blocks, validate

REPO_ROOT = Path(__file__).resolve().parents[2]
TF_DIR = REPO_ROOT / "terraform"


def run_demo() -> None:
    started = time.perf_counter()
    blocks = load_blocks(TF_DIR)
    report = validate(blocks)
    elapsed_ms = (time.perf_counter() - started) * 1000

    resources = [b for b in blocks if b.kind == "resource"]
    print("Validating terraform/ (no AWS account, no Terraform binary needed)")
    print(f"  files parsed:        {len(list(TF_DIR.glob('*.tf')))}")
    print(f"  blocks extracted:    {len(blocks)} ({len(resources)} resources)")
    print(f"  checks passed:       {report.passed}/{len(report.checks)}")
    for failure in report.failures:
        print(f"  FAIL: {failure}")
    print(f"  validation time:     {elapsed_ms:.1f} ms")

    print("\nNow the regression I actually worry about: someone makes the")
    print("bucket public to debug a 403 and forgets to revert it.")
    broken_text = (TF_DIR / "main.tf").read_text(encoding="utf-8").replace(
        "block_public_policy     = true", "block_public_policy     = false", 1
    )
    rest = ""
    for name in ("variables.tf", "outputs.tf", "versions.tf"):
        rest += (TF_DIR / name).read_text(encoding="utf-8") + "\n"
    broken = validate(extract_blocks(broken_text, "main.tf") + extract_blocks(rest, "rest"))
    print(f"  checks passed:       {broken.passed}/{len(broken.checks)}")
    for failure in broken.failures:
        print(f"  caught: {failure}")

    assert report.ok, "shipped Terraform must pass its own validator"
    assert not broken.ok, "validator must catch a public bucket"
    print("\nResult: shipped config passes, public-bucket regression is caught.")


if __name__ == "__main__":
    run_demo()
