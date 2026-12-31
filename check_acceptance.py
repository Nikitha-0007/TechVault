"""Verify traceability across the Phase 1 backlog and acceptance review."""

import ast
import csv
from collections import Counter
from pathlib import Path

checks = {
    1: "check_bulk.py",
    2: "check_fresh.py check_formats.py check_evidence.py test_evidence.py check_labels.py test_labels.py docs/resume-labels.csv leads_match.py test_agreement.py docs/resume-inspection.md test_layout.py docs/layout-model.md docs/model-evaluation.json",
    3: "check_browser.py test_contact_and_taxonomy",
    4: "test_quality",
    5: "check_documents.py test_versions",
    6: "check_load.py check_concurrent.py",
    7: "test_tracker test_sync.py check_excel_native.ps1 check_evidence.py leads_copy.py test_leads.py preserve.py test_preserve.py check_leads_browser.py",
    8: "test_profile_audit test_index test_signed_audit",
    9: "test_index test_stack_match",
    10: "test_policy",
    11: "test_sync check_details.py test_review.py",
    12: "test_match check_details.py test_review.py",
    13: "test_sync leads_copy.py test_leads.py preserve.py test_preserve.py check_leads_browser.py check_details.py test_review.py",
    14: "test_manual check_details.py test_review.py",
    15: "test_manual preserve.py test_preserve.py check_details.py test_review.py",
    16: "test_manual check_details.py test_review.py",
    17: "test_sync preserve.py test_preserve.py check_details.py test_review.py check_leads_browser.py",
    18: "test_manual preserve.py test_preserve.py check_details.py test_review.py",
    19: "test_protected check_details.py test_review.py",
    20: "test_protected check_details.py test_review.py",
    21: "test_sync check_details.py test_review.py check_browser.py",
    35: "test_policy test_invite_reset",
    36: "test_bench_intake test_team_access",
    37: "test_roles test_policy",
    38: "test_removal test_scoped_access",
    39: "test_team_access test_scoped_access",
    40: "test_team_access",
    41: "test_team_access",
    42: "test_team_access test_scoped_access check_dashboard.py",
    43: "test_scoped_access test_pg_runtime",
    44: "check_browser.py compose.yaml requirements-test.txt Laptop.ps1 laptop_check.py Start-TechVault.cmd check_install.py Verify-Setup.cmd",
    45: "test_policy check_tls.py",
    46: "check_bulk.py check_dashboard.py check_auto.py",
    47: "check_documents.py",
    48: "check_pipeline.py",
    49: "check_experience.py",
    50: "check_browser.py test_profile check_auto.py test_layout.py",
    51: "check_browser.py",
    52: "test_stack_match test_soft",
    53: "test_index test_workbench check_dashboard.py",
    54: "test_tracker test_sync.py check_excel_native.ps1 check_evidence.py table_preview.py test_preview.py leads_copy.py test_leads.py preserve.py test_preserve.py check_leads_browser.py",
    55: "check_pipeline.py check_evidence.py test_evidence.py leads_copy.py test_leads.py leads_match.py preserve.py test_preserve.py check_leads_browser.py",
    56: "manual review_session.py Start-Review.cmd docs/RELEASE-CHECKLIST.md check_dashboard.py",
    68: "test_profile",
    69: "test_grounding test_proposal_scope test_instruction_review test_model_contract",
    72: "test_revoke check_tls.py",
    74: "check_tls.py test_smtp",
    75: "test_session_timeout test_refresh",
    76: "test_pg_policy test_pg_runtime",
    77: "test_signed_audit test_retention.py audit_retention.py docs/RELEASE-CHECKLIST.md laptop_audit.py test_laptop_audit.py Laptop.ps1 worker.py Verify-Audit.cmd",
    78: "test_throttle",
    79: "test_attributes test_model_contract",
    80: "test_transport check_documents.py check_scanner.py",
    81: "check_live.py",
    82: "check_fresh.py test_layout.py",
    83: "test_profile check_documents.py",
    84: "test_quality",
    85: "test_profile test_workbench",
    86: "test_profile",
}


def audit():
    root = Path(__file__).resolve().parent

    def read(name):
        with (root / "docs" / name).open(encoding="utf8", newline="") as f:
            return list(csv.DictReader(f))

    backlog = [row for row in read("backlog.csv") if row["Phase"] in ("A", "B", "C")]
    results = read("phase1-acceptance.csv")
    review = {r["ID"]: r for r in results}
    assert len(backlog) == len(results) == len(review) == len(checks) == 59
    functions = {
        f.name
        for path in root.glob("test_*.py")
        for f in ast.walk(ast.parse(path.read_text(encoding="utf8")))
        if isinstance(f, ast.FunctionDef)
    }
    for task in backlog:
        key = task["ID"]
        item = review[key]
        assert (
            task["Acceptance"] == item["Criterion"] and task["Phase"] == item["Phase"]
        ), key
        assert (
            item["Evidence and limitations"] == task["Acceptance result"]
            and task["Acceptance result"]
        ), key
        assert item["Checks"] == checks[int(key[3:])], key
        for ref in item["Checks"].split():
            if ref == "manual":
                assert key == "TV-056"
            elif "." in ref:
                assert (root / ref).is_file(), ref
            else:
                assert ref in functions, ref
    print(
        "59 criteria reconciled. Evidence categories",
        Counter(r["Assessment"] for r in results),
    )


if __name__ == "__main__":
    audit()
