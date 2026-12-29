# Changelog

All notable changes to this project are recorded here. Dates are the day the
change landed in this repo.

## Unreleased

- Terraform: S3 ownership controls (`BucketOwnerEnforced`, ACLs disabled)
  and a CloudFront response-headers policy (HSTS, frame denial, nosniff,
  referrer policy) attached to the distribution; validator pins both
  (43 checks, was 35).
- Layered service/API: extra policy rules with severity/remediation
  (`rules.py`: hardcoded keys, wildcard actions, force-destroy, HTTP
  origins, cost traps), scored runs in SQLite, run comparison, SARIF
  export, inventory with filtering/pagination, typed errors, JSON logging.
- CLI subcommands `validate|serve|history|inventory|export|compare`;
  bare positional directory keeps the original output.
- Dockerfile, docker-compose, Makefile, `.env.example`, architecture/API docs.

## 0.1.0

- Initial release: core engine, CLI, demo, tests and CI.
