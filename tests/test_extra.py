import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from terraform_aws_static_site.rules import scan_text
from terraform_aws_static_site.service import ValidationService
from terraform_aws_static_site.storage import HistoryRepository
ROOT = Path(__file__).resolve().parents[1]
class ExtraTests(unittest.TestCase):
    def test_deletion_and_encryption_rules(self):
        rules = {f.rule for f in scan_text("deletion_protection = false\nencrypted = false")}
        self.assertEqual(rules, {"deletion-protection-off", "unencrypted-ebs"})
    def test_history_pagination_and_filter(self):
        svc = ValidationService(HistoryRepository(":memory:"), default_dir=ROOT/"terraform")
        svc.validate_directory(label="run-a"); svc.validate_directory(label="run-b")
        self.assertEqual(svc.history(query="run-a")["total"], 1)
        self.assertTrue(svc.history(limit=1)["has_more"])
    def test_compare_identical_runs_no_delta(self):
        svc = ValidationService(HistoryRepository(":memory:"), default_dir=ROOT/"terraform")
        a = svc.validate_directory(); b = svc.validate_directory()
        diff = svc.compare(a["run_id"], b["run_id"])
        self.assertEqual(diff["score_delta"], 0); self.assertEqual(diff["new_failures"], [])
if __name__ == "__main__": unittest.main()
