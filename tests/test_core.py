"""Tests for the parts of Treasury Copilot that are plain code (no AI, no internet).

Run them with:   pytest
"""
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def run_from_project_root(monkeypatch):
    """exposure.py reads data/ using a relative path, so run from the project root."""
    monkeypatch.chdir(ROOT)


# ---------------------------------------------------------------
# Exposure engine
# ---------------------------------------------------------------
import exposure  # noqa: E402


def _by_key(findings):
    return {f["key"]: f for f in findings}


def test_exposure_statuses():
    f = _by_key(exposure.analyze())
    assert len(f) == 6
    assert f["EUR|payable|0-90 days"]["status"] == "OK"
    assert f["EUR|payable|91-180 days"]["status"] == "UNDER-HEDGED"
    assert f["GBP|receivable|0-90 days"]["status"] == "OVER-HEDGED"
    assert f["USD|receivable|0-90 days"]["status"] == "UNDER-HEDGED"
    assert f["USD|receivable|91-180 days"]["status"] == "UNDER-HEDGED"
    assert f["USD|receivable|over 180 days"]["status"] == "OK"


def test_exposure_four_items_need_action():
    actionable = [x for x in exposure.analyze() if x["status"] != "OK"]
    assert len(actionable) == 4


def test_biggest_gap_needs_head_of_treasury_and_two_approvals():
    f = _by_key(exposure.analyze())["USD|receivable|91-180 days"]
    assert f["action_amount"] == 1_000_000
    assert f["action_inr"] == 9 * exposure.CRORE        # 1,000,000 USD x 90
    assert f["required_role"] == "Head of Treasury"
    assert f["approvals_needed"] == 2


@pytest.mark.parametrize(
    "crore, role, approvals",
    [
        (2, "Treasury Manager", 1),        # limit is "up to 2 crore", inclusive
        (2.0000001, "Head of Treasury", 1),
        (5, "Head of Treasury", 1),        # over 5 crore needs a second approver
        (5.0000001, "Head of Treasury", 2),
        (10, "Head of Treasury", 2),
        (10.0000001, "CFO", 2),
    ],
)
def test_approval_limits(crore, role, approvals):
    inr = crore * exposure.CRORE
    assert exposure.required_role(inr) == role
    assert exposure.approvals_needed(inr) == approvals


# ---------------------------------------------------------------
# Approval rules (who may approve what)
# ---------------------------------------------------------------
import approval_rules as ar  # noqa: E402


@pytest.fixture
def big_item():
    return _by_key(exposure.analyze())["USD|receivable|91-180 days"]


def _record(item, name, decision="approved"):
    return {"finding_key": item["key"], "decision": decision, "approver_name": name}


def test_manager_cannot_approve_big_item(big_item):
    msg = ar.check_approval(big_item, "Asha", "Treasury Manager", "approved", "ok", [])
    assert msg and "Head of Treasury" in msg


def test_analyst_can_never_approve(big_item):
    assert ar.check_approval(big_item, "Ravi", "Treasury Analyst", "approved", "ok", [])


def test_reason_and_name_required(big_item):
    assert ar.check_approval(big_item, "Vikram", "Head of Treasury", "approved", "", [])
    assert ar.check_approval(big_item, " ", "Head of Treasury", "approved", "ok", [])


def test_two_approvals_flow_and_segregation_of_duties(big_item):
    records = []
    assert ar.check_approval(big_item, "Vikram", "Head of Treasury", "approved", "ok", records) is None
    records.append(_record(big_item, "Vikram"))
    assert ar.finding_status(big_item, records) == "AWAITING APPROVAL (1 of 2 done)"

    # the same person cannot give the second approval (even with different capitals)
    msg = ar.check_approval(big_item, "vikram", "Head of Treasury", "approved", "ok", records)
    assert msg and "Segregation of duties" in msg

    assert ar.check_approval(big_item, "Meera", "CFO", "approved", "ok", records) is None
    records.append(_record(big_item, "Meera"))
    assert ar.finding_status(big_item, records) == "FULLY APPROVED"
    # nothing more can be decided once it is fully approved
    assert ar.check_approval(big_item, "Meera", "CFO", "rejected", "ok", records)


def test_one_rejection_ends_it(big_item):
    records = [_record(big_item, "Vikram", "rejected")]
    assert ar.finding_status(big_item, records) == "REJECTED"


# ---------------------------------------------------------------
# Crypto + audit trail (uses throw-away keys and a throw-away database)
# ---------------------------------------------------------------
import audit  # noqa: E402
import crypto_service as cs  # noqa: E402


@pytest.fixture
def clean_crypto(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "KEY_DIR", tmp_path / "keys")
    monkeypatch.setattr(cs, "_loaded", {})
    monkeypatch.setattr(audit, "DB_FILE", str(tmp_path / "audit.db"))


def _approval(name):
    return {"finding_key": "USD|x", "decision": "approved",
            "approver_name": name, "approver_role": "CFO", "reason": "test"}


def test_signatures_verify_and_detect_changes(clean_crypto):
    data = b"approve 9 crore"
    sigs = cs.sign_all(data)
    assert set(sigs) == {"ML-DSA-65", "Ed25519"}
    assert cs.verify_all(data, sigs)[0] is True
    ok, reason = cs.verify_all(b"approve 90 crore", sigs)
    assert ok is False and "INVALID" in reason


def test_post_quantum_signature_sizes(clean_crypto):
    sizes = cs.size_report()
    assert sizes["ML-DSA-65"]["public_key_bytes"] == 1952
    assert sizes["ML-DSA-65"]["signature_bytes"] == 3309
    assert sizes["Ed25519"]["public_key_bytes"] == 32
    assert sizes["Ed25519"]["signature_bytes"] == 64


def test_clean_trail_verifies(clean_crypto):
    for n in ["A", "B", "C"]:
        audit.add_record(_approval(n))
    assert all(r["ok"] for r in audit.verify_trail())


def test_basic_tampering_is_caught_by_hash(clean_crypto):
    for n in ["A", "B", "C"]:
        audit.add_record(_approval(n))
    audit.simulate_tampering(2, fix_hash=False)
    results = {r["id"]: r for r in audit.verify_trail()}
    assert results[2]["ok"] is False and "hash" in results[2]["reason"]
    assert results[1]["ok"] and results[3]["ok"]


def test_skilled_tampering_is_caught_by_signature(clean_crypto):
    for n in ["A", "B", "C"]:
        audit.add_record(_approval(n))
    audit.simulate_tampering(2, fix_hash=True)
    results = {r["id"]: r for r in audit.verify_trail()}
    assert results[2]["ok"] is False and "ML-DSA-65" in results[2]["reason"]
    assert results[3]["ok"] is False          # the chain after it is broken too


def test_undo_restores_trail(clean_crypto):
    for n in ["A", "B"]:
        audit.add_record(_approval(n))
    raw = audit.get_raw(1)
    audit.simulate_tampering(1, fix_hash=True)
    assert not all(r["ok"] for r in audit.verify_trail())
    audit.restore_raw(1, raw["record_json"], raw["record_hash"])
    assert all(r["ok"] for r in audit.verify_trail())


def test_cbom_file_is_valid_json():
    bom = json.loads((ROOT / "crypto-bom.json").read_text(encoding="utf-8"))
    assert any(a["algorithm"] == "ML-DSA-65" and a["quantum_safe"] is True for a in bom["assets"])
