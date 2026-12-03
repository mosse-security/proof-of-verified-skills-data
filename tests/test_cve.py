from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scrapers.assessors.cve import CveScraper
from scrapers.taxonomy import apply_mitre_cve_trust_policy


class CveLedgerTests(unittest.TestCase):
    def test_trust_policy_migrates_old_mitre_cve_record(self) -> None:
        record = {
            "assessor-id": "mitre",
            "label": "CVE-2026-12345",
            "povs-taxonomy": {"trusted": "unknown", "explanation": "Old policy."},
        }

        apply_mitre_cve_trust_policy(record)

        self.assertIs(record["povs-taxonomy"]["trusted"], True)
        self.assertIn("globally trusted", record["povs-taxonomy"]["explanation"])

    def test_unknown_source_commit_never_resumes_a_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            ledger = Path(temporary) / "processed-cves-2026.txt"
            signature = (123, 456)
            ledger.write_text(
                "\n".join(CveScraper._ledger_header("unknown", signature, 2026).splitlines())
                + "\ncves/2026/10xxx/CVE-2026-12345.json\n",
                encoding="utf-8",
            )

            processed, resumable = CveScraper._read_processed_ledger(
                ledger, "unknown", signature, 2026
            )

            self.assertFalse(resumable)
            self.assertEqual(processed, set())


if __name__ == "__main__":
    unittest.main()
