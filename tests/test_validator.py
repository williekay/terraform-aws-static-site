import unittest
from pathlib import Path

from terraform_aws_static_site.validator import (
    extract_blocks,
    load_blocks,
    validate,
    validate_directory,
)

TF_DIR = Path(__file__).resolve().parents[1] / "terraform"


def mutated(old: str, new: str):
    text = (TF_DIR / "main.tf").read_text(encoding="utf-8")
    assert old in text, f"mutation target missing: {old!r}"
    blocks = extract_blocks(text.replace(old, new), "main.tf")
    for name in ("variables.tf", "outputs.tf", "versions.tf"):
        blocks += extract_blocks((TF_DIR / name).read_text(encoding="utf-8"), name)
    return validate(blocks)


class ExtractBlocksTests(unittest.TestCase):
    def test_extracts_resource_type_and_name(self):
        blocks = extract_blocks('resource "aws_s3_bucket" "site" {\n  bucket = "x"\n}\n')
        self.assertEqual(len(blocks), 1)
        self.assertEqual((blocks[0].kind, blocks[0].type, blocks[0].name),
                         ("resource", "aws_s3_bucket", "site"))

    def test_braces_inside_strings_do_not_end_block(self):
        text = 'resource "aws_s3_bucket" "site" {\n  bucket = "a{b}c"\n}\n'
        blocks = extract_blocks(text)
        self.assertIn("a{b}c", blocks[0].body)

    def test_nested_blocks_stay_inside_body(self):
        text = ('resource "aws_cloudfront_distribution" "site" {\n'
                '  origin {\n    domain_name = "x"\n  }\n}\n')
        blocks = extract_blocks(text)
        self.assertIn("domain_name", blocks[0].body)

    def test_unbalanced_braces_raise(self):
        with self.assertRaises(ValueError):
            extract_blocks('resource "aws_s3_bucket" "site" {\n  bucket = "x"\n')

    def test_comments_are_ignored(self):
        text = '# resource "aws_s3_bucket" "fake" {}\nresource "aws_s3_bucket" "real" {}\n'
        blocks = extract_blocks(text)
        self.assertEqual([b.name for b in blocks], ["real"])


class ShippedConfigTests(unittest.TestCase):
    def test_shipped_terraform_passes_every_check(self):
        report = validate_directory(TF_DIR)
        self.assertEqual(report.failures, [])
        self.assertGreaterEqual(len(report.checks), 25)

    def test_all_tf_files_are_loaded(self):
        blocks = load_blocks(TF_DIR)
        sources = {b.source for b in blocks}
        self.assertEqual(sources, {"main.tf", "variables.tf", "outputs.tf", "versions.tf"})


class RegressionTests(unittest.TestCase):
    def test_public_policy_flag_is_caught(self):
        report = mutated("block_public_policy     = true", "block_public_policy     = false")
        self.assertFalse(report.ok)
        self.assertTrue(any("block_public_policy" in f for f in report.failures))

    def test_http_allowed_is_caught(self):
        report = mutated('viewer_protocol_policy = "redirect-to-https"',
                         'viewer_protocol_policy = "allow-all"')
        self.assertTrue(any("HTTPS" in f for f in report.failures))

    def test_old_tls_floor_is_caught(self):
        report = mutated('minimum_protocol_version       = "TLSv1.2_2021"',
                         'minimum_protocol_version       = "TLSv1"')
        self.assertTrue(any("TLS" in f for f in report.failures))

    def test_versioning_disabled_is_caught(self):
        report = mutated('status = "Enabled"', 'status = "Suspended"')
        self.assertTrue(any("versioning" in f for f in report.failures))

    def test_public_acl_is_caught(self):
        report = mutated('force_destroy = false\n}\n\nresource "aws_s3_bucket_public_access_block"',
                         'force_destroy = false\n  acl = "public-read"\n}\n\nresource "aws_s3_bucket_public_access_block"')
        self.assertTrue(any("public ACL" in f for f in report.failures))

    def test_missing_resource_is_caught(self):
        blocks = [b for b in load_blocks(TF_DIR)
                  if b.type != "aws_cloudfront_origin_access_control"]
        report = validate(blocks)
        self.assertTrue(any("origin_access_control" in f for f in report.failures))


if __name__ == "__main__":
    unittest.main()
