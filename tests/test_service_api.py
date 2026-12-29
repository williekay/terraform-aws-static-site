"""Service/rules/API tests. Submitted Terraform snippets are synthetic."""
import json, sys, threading, unittest, urllib.request, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from terraform_aws_static_site.api import make_server
from terraform_aws_static_site.config import Settings
from terraform_aws_static_site.errors import ConfigError, NotFoundError, ValidationError
from terraform_aws_static_site.rules import scan_text, sort_findings
from terraform_aws_static_site.service import ValidationService
from terraform_aws_static_site.storage import HistoryRepository

ROOT = Path(__file__).resolve().parents[1]

def make_service():
    return ValidationService(HistoryRepository(":memory:"), default_dir=ROOT / "terraform")

class RulesTests(unittest.TestCase):
    def rules(self, text): return {f.rule for f in scan_text(text)}
    def test_hardcoded_keys(self):
        self.assertIn("hardcoded-access-key", self.rules('access_key = "AKIAEXAMPLE"'))
        self.assertIn("hardcoded-secret-key", self.rules('secret_key = "shh"'))
        self.assertIn("aws-key-id-literal", self.rules('x = "' + "AKIA" + 'IOSFODNN7EXAMPLE"'))
    def test_wildcard_and_force_destroy(self):
        self.assertIn("wildcard-action", self.rules('Action = "s3:*"'))
        self.assertIn("force-destroy", self.rules("force_destroy = true"))
        self.assertNotIn("force-destroy", self.rules("force_destroy = false"))
    def test_http_origin_and_public_acl(self):
        self.assertIn("http-origin", self.rules('origin_protocol_policy = "http-only"'))
        self.assertIn("public-acl", self.rules('acl = "public-read"'))
    def test_price_class_only_when_assigned(self):
        self.assertIn("price-class-all", self.rules('price_class = "PriceClass_All"'))
        self.assertNotIn("price-class-all", self.rules('contains(["PriceClass_All"], var.x)'))
    def test_absence_rules(self):
        found = self.rules('resource "aws_s3_bucket" "x" {}')
        self.assertIn("no-lifecycle", found)
        found = self.rules('resource "aws_cloudfront_distribution" "x" {}')
        self.assertIn("no-access-logs", found)
    def test_sort_by_severity(self):
        findings = sort_findings(scan_text('acl = "public-read"\nprice_class = "PriceClass_All"'))
        self.assertEqual(findings[0].severity, "critical")

class ServiceTests(unittest.TestCase):
    def setUp(self): self.svc = make_service()
    def test_shipped_stack_scores_100(self):
        result = self.svc.validate_directory()
        self.assertTrue(result["ok"]); self.assertEqual(result["score"], 100)
        self.assertEqual(result["checks_passed"], result["checks_total"])
        self.assertEqual(result["findings"], [])
    def test_validate_text_with_secret_fails(self):
        result = self.svc.validate_text('provider "aws" { access_key = "' + "AKIA" + 'IOSFODNN7EXAMPLE" }')
        self.assertFalse(result["ok"])
        self.assertTrue(any(f["severity"] == "critical" for f in result["findings"]))
        self.assertLess(result["score"], 100)
    def test_validate_text_validation(self):
        with self.assertRaises(ValidationError): self.svc.validate_text("")
        with self.assertRaises(ValidationError): self.svc.validate_text('resource "x" "y" {')
        with self.assertRaises(ValidationError): self.svc.validate_directory("/nope")
    def test_inventory_filter_paginate(self):
        page = self.svc.inventory(kind="resource", limit=3)
        self.assertEqual(len(page["items"]), 3); self.assertGreater(page["total"], 3)
        page = self.svc.inventory(query="cloudfront")
        self.assertTrue(all("cloudfront" in i["address"] for i in page["items"]))
    def test_history_compare_sarif(self):
        good = self.svc.validate_directory()
        bad = self.svc.validate_text('resource "aws_s3_bucket" "x" { force_destroy = true }',
                                     label="synthetic-bad")
        history = self.svc.history()
        self.assertEqual(history["total"], 2)
        self.assertEqual(self.svc.history(status="failed")["total"], 1)
        diff = self.svc.compare(good["run_id"], bad["run_id"])
        self.assertLess(diff["score_delta"], 0)
        self.assertIn("force-destroy", diff["new_findings"])
        sarif = self.svc.sarif(bad["run_id"])
        self.assertEqual(sarif["version"], "2.1.0")
        self.assertTrue(sarif["runs"][0]["results"])
        with self.assertRaises(NotFoundError): self.svc.get_run(9999)
    def test_metrics_health(self):
        self.svc.validate_directory()
        self.assertEqual(self.svc.metrics()["latest_score"], 100)
        self.assertEqual(self.svc.health()["status"], "ok")
    def test_settings(self):
        self.assertEqual(Settings.from_env({"TFSTATIC_PORT": "9004"}).port, 9004)
        with self.assertRaises(ConfigError): Settings(page_size=0)

class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(make_service(), "127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close()
    def call(self, method, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    def test_validate_and_history(self):
        status, result = self.call("POST", "/validate", {})
        self.assertEqual(status, 200); self.assertEqual(result["score"], 100)
        self.assertGreaterEqual(self.call("GET", "/history")[1]["total"], 1)
        run_id = result["run_id"]
        self.assertEqual(self.call("GET", f"/runs/{run_id}")[1]["run_id"], run_id)
        self.assertEqual(self.call("GET", f"/runs/{run_id}/sarif")[1]["version"], "2.1.0")
    def test_inventory_and_health(self):
        self.assertEqual(self.call("GET", "/health")[1]["status"], "ok")
        self.assertGreater(self.call("GET", "/inventory?kind=variable")[1]["total"], 0)
    def test_bad_text_400_and_404(self):
        self.assertEqual(self.call("POST", "/validate/text", {"text": ""})[0], 400)
        self.assertEqual(self.call("GET", "/runs/9999")[0], 404)

if __name__ == "__main__":
    unittest.main()
