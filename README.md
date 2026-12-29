# Terraform AWS Static Site

I kept seeing static sites hosted from public S3 buckets because that is the
fastest way to make the 403 go away. This is the setup I use instead:
Terraform for a private S3 bucket behind CloudFront, where the bucket is
never public and the distribution is the only reader. A Python validator
checks the secure defaults in CI, so a hurried change that opens the bucket
fails a test instead of shipping.

**Honest status: I have not deployed this to AWS.** There is no live site
behind this repo and I am not claiming one. The Terraform is written to
apply cleanly (pinned provider, validated variables, no hardcoded account
values), and everything I can verify offline is verified by the validator
and its tests. `terraform validate` / `plan` against a real account is the
step I have not run.

Python 3.11+, standard library only for the validator. Terraform >= 1.6 and
the AWS provider ~> 5.0 for the infrastructure itself.

## Architecture

```
  visitor --HTTPS--> CloudFront --OAC (sigv4)--> private S3 bucket
                        |                            ^
                        | access logs                | bucket policy:
                        v                            | only this distribution
                   private log bucket                | (AWS:SourceArn pinned)
```

Secure defaults, all enforced by the validator:

- All four S3 public-access-block flags on, for the site and log buckets.
- Origin Access Control with `signing_behavior = "always"`, sigv4. No legacy
  Origin Access Identity, no public website endpoint.
- Bucket policy allows only the CloudFront service principal, pinned to this
  distribution's ARN with `AWS:SourceArn`. No wildcard principal, no public ACL.
- `redirect-to-https`, minimum TLS `TLSv1.2_2021`, compression on.
- Versioning and default encryption on; old versions expire after 90 days.
- 403/404 serve `index.html`, so single-page apps and pretty URLs work
  without leaking S3 XML errors.
- Optional custom domain with an ACM certificate (must be in us-east-1, as
  CloudFront requires), optional access-log bucket.

## Quickstart

Run the validator demo (no AWS account, no Terraform binary needed):

```bash
python scripts/demo.py
PYTHONPATH=src python -m terraform_aws_static_site   # every check, listed
PYTHONPATH=src python -m unittest discover -s tests -v
```

Deploy it for real (your account, your bill, mostly CloudFront requests):

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # set a unique bucket_name
terraform init
terraform plan
terraform apply
aws s3 sync ../dist "s3://$(terraform output -raw site_bucket_name)" --delete
aws cloudfront create-invalidation \
  --distribution-id "$(terraform output -raw cloudfront_distribution_id)" \
  --paths '/*'
```

Remote state is deliberately not configured. Add an S3 backend with locking
before using this anywhere shared; the `.gitignore` already excludes state
and `terraform.tfvars`.

## Demo, measured

`python scripts/demo.py` validates the shipped Terraform, then flips
`block_public_policy` to `false` in memory (the exact regression I worry
about) and validates again. Real output from my run:

```
Validating terraform/ (no AWS account, no Terraform binary needed)
  files parsed:        4
  blocks extracted:    25 (12 resources)
  checks passed:       43/43
  validation time:     3.6 ms

Now the regression I actually worry about: someone makes the
bucket public to debug a 403 and forgets to revert it.
  checks passed:       42/43
  caught: public access block 'site' sets block_public_policy = true

Result: shipped config passes, public-bucket regression is caught.
```

32 tests cover the original validator areas plus policy rules, scored runs, comparison, SARIF export, inventory, API, storage and config. Original coverage: block extraction (braces inside strings, nested blocks,
comments, unbalanced input) and each regression class: public policy flag,
HTTP allowed, old TLS floor, versioning off, public ACL, missing resource.

## Limitations

- Not deployed or `terraform plan`-verified against AWS (see status above).
- The validator is a brace-matching block extractor plus targeted checks,
  not an HCL parser. It will not catch a syntactically invalid expression,
  a bad variable reference, or semantic errors Terraform itself would catch.
  It exists to pin the security defaults, not to replace `terraform validate`.
- Security headers (HSTS, frame denial, nosniff, referrer policy) and
  BucketOwnerEnforced ownership are now in the stack and pinned by the
  validator. Still no WAF, no Route 53 records, no ACM certificate creation. DNS and the
  certificate are inputs, because they usually live in a different stack.
- One origin, one behavior. Sites needing path-based routing to an API
  need a second origin and ordered cache behaviors.

## Service layer, API and history (deepened 2026-12-29)

I deepened this from a core-plus-CLI project into a layered service,
without changing the core behaviour above:

```mermaid
flowchart TD
    CLI[CLI] --> SVC[service.py]
    API[api.py HTTP JSON] --> SVC
    SVC --> CORE[core engine]
    SVC --> DB[(SQLite history)]
```

Quickstart:

```bash
make test                                   # 32 tests
PYTHONPATH=src python3 -m terraform_aws_static_site serve --port 8004
curl -s localhost:8004/health
docker compose up --build                   # non-root, healthchecked
```

Docker build and run verified Dec 29, 2026: image `williekay/terraform-aws-static-site:local` built from this Dockerfile and the container health endpoint returned 200.

Endpoints: `GET /health`, `GET /metrics`, `POST /validate`, `POST /validate/text`, `GET /inventory?kind=&q=`, `GET /history?status=`, and more
in [docs/api.md](docs/api.md). Architecture notes:
[docs/architecture.md](docs/architecture.md). Config is env/JSON
(`TFSTATIC_*`, see `.env.example`); logs are structured JSON;
errors are typed with stable codes.

Real output from my re-run:

```text
43 / 43 checks, score 100, findings []
synthetic bad input: ok=False, score 0, findings ['force-destroy', 'no-lifecycle']
```

Measured: Re-ran 2026-12-29: shipped Terraform passes 43/43 checks, score 100, zero policy findings; flipping `block_public_policy` to false in the demo is caught (42/43). I still have not deployed this to AWS or run `terraform plan` against a real account, and I am not claiming otherwise.

Design decisions and tradeoffs: The score combines core checks with policy findings, because a stack that passes every structural check while containing a hardcoded key is not a 100. Absence rules (no lifecycle, no access logs) judge the whole stack, not single files, after per-file scanning produced false positives on outputs.tf. SARIF export exists so findings can land in code-scanning UIs instead of dying in a terminal.

Honest limitations: Not deployed/`terraform plan`-verified; validator is not an HCL parser; no WAF, Route 53 or ACM creation; one origin/behavior; policy rules are regex-based and can miss obfuscated values.

Roadmap:

- `terraform validate` in CI with a pinned provider cache
- WAF managed rules as an optional module
- Multi-origin behaviors for API paths
- Checkov/tfsec comparison harness to measure rule coverage
