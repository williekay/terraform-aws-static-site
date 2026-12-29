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
  blocks extracted:    23 (10 resources)
  checks passed:       35/35
  validation time:     3.6 ms

Now the regression I actually worry about: someone makes the
bucket public to debug a 403 and forgets to revert it.
  checks passed:       34/35
  caught: public access block 'site' sets block_public_policy = true

Result: shipped config passes, public-bucket regression is caught.
```

13 tests cover block extraction (braces inside strings, nested blocks,
comments, unbalanced input) and each regression class: public policy flag,
HTTP allowed, old TLS floor, versioning off, public ACL, missing resource.

## Limitations

- Not deployed or `terraform plan`-verified against AWS (see status above).
- The validator is a brace-matching block extractor plus targeted checks,
  not an HCL parser. It will not catch a syntactically invalid expression,
  a bad variable reference, or semantic errors Terraform itself would catch.
  It exists to pin the security defaults, not to replace `terraform validate`.
- No WAF, no Route 53 records, no ACM certificate creation. DNS and the
  certificate are inputs, because they usually live in a different stack.
- One origin, one behavior. Sites needing path-based routing to an API
  need a second origin and ordered cache behaviors.
