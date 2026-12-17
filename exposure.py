"""FX exposure engine: plain Python, no AI.

All numbers in the app are calculated here. The AI is only allowed to
explain them later, never to calculate them.
"""
import csv
import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

AS_OF = date(2026, 12, 4)   # "today" for the sample data
DATA_DIR = Path("data")

# Sample exchange rates to INR (made up for the demo)
FX_TO_INR = {"USD": 90.0, "EUR": 98.0, "GBP": 114.0}
CRORE = 10_000_000


def load_buckets():
    """Load hedge-ratio bucket rules from policies/fx_hedging.json."""
    with open(Path("policies") / "fx_hedging.json", encoding="utf-8") as f:
        data = json.load(f)
        buckets = []
        for b in data["buckets"]:
            buckets.append((
                b["label"],
                b["first_day"],
                b["last_day"],
                b["min_ratio"],
                b["max_ratio"],
            ))

    return buckets



# Hedge-ratio rules, copied from policies/fx_hedging_policy.md (section 2)
# (label, first day, last day, minimum ratio, maximum ratio)
BUCKETS = load_buckets()

# A receivable is protected by selling the currency forward;
# a payable is protected by buying it forward.
DIRECTION_FOR = {"receivable": "sell", "payable": "buy"}
WORD_FOR = {"receivable": "receivables", "payable": "payables"}


def _read(filename):
    with open(DATA_DIR / filename, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _bucket(due, as_of):
    days = max((due - as_of).days, 0)
    for b in BUCKETS:
        if b[1] <= days <= b[2]:
            return b
    raise ValueError(f"No bucket for {days} days")


def required_role(inr):
    """Lowest role allowed to approve, copied from policies/approval_matrix.md."""
    if inr <= 2 * CRORE:
        return "Treasury Manager"
    if inr <= 10 * CRORE:
        return "Head of Treasury"
    return "CFO"


def approvals_needed(inr):
    """Transactions above INR 5 crore need two approvers (approval_matrix.md)."""
    return 2 if inr > 5 * CRORE else 1


def approver_for(inr):
    who = required_role(inr)
    if approvals_needed(inr) == 2:
        who += " + a second approver"
    return who


def analyze(as_of=AS_OF):
    exposure = defaultdict(float)   # (currency, type, bucket) -> amount
    hedged = defaultdict(float)

    for row in _read("invoices.csv"):
        due = datetime.strptime(row["due_date"], "%Y-%m-%d").date()
        key = (row["currency"], row["type"], _bucket(due, as_of)[0])
        exposure[key] += float(row["amount"])

    direction_to_type = {v: k for k, v in DIRECTION_FOR.items()}
    for row in _read("hedges.csv"):
        maturity = datetime.strptime(row["maturity_date"], "%Y-%m-%d").date()
        kind = direction_to_type[row["direction"]]
        key = (row["currency"], kind, _bucket(maturity, as_of)[0])
        hedged[key] += float(row["amount"])

    rules = {b[0]: b for b in BUCKETS}
    findings = []
    for key in sorted(set(exposure) | set(hedged)):
        currency, kind, label = key
        _, _, _, min_r, max_r = rules[label]
        exp, hed = exposure[key], hedged[key]
        ratio = hed / exp if exp else None

        status, action = "OK", 0.0
        if exp == 0:
            status, action = "OVER-HEDGED", hed            # hedge with nothing to protect
        elif ratio < min_r - 1e-9:
            status, action = "UNDER-HEDGED", min_r * exp - hed
        elif ratio > max_r + 1e-9:
            status, action = "OVER-HEDGED", hed - max_r * exp

        action_inr = action * FX_TO_INR[currency]
        needs_action = status != "OK"
        findings.append({
            "key": f"{currency}|{kind}|{label}",
            "required_role": required_role(action_inr) if needs_action else "",
            "approvals_needed": approvals_needed(action_inr) if needs_action else 0,
            "currency": currency,
            "type": kind,
            "bucket": label,
            "exposure": exp,
            "hedged": hed,
            "ratio": ratio,
            "min_ratio": min_r,
            "max_ratio": max_r,
            "status": status,
            "action_amount": round(action, 2),
            "action_inr": round(action_inr, 2),
            "approver": approver_for(action_inr) if status != "OK" else "",
        })
    return findings


def describe(f):
    """One plain-English line of facts per finding (built by code, not AI)."""
    ratio = "n/a" if f["ratio"] is None else f"{f['ratio']:.0%}"
    line = (
        f"{f['currency']} {WORD_FOR[f['type']]} due in {f['bucket']}: "
        f"exposure {f['currency']} {f['exposure']:,.0f}, hedged {f['currency']} {f['hedged']:,.0f} "
        f"({ratio}); policy requires {f['min_ratio']:.0%} to {f['max_ratio']:.0%}. "
        f"Status: {f['status']}."
    )
    if f["status"] == "UNDER-HEDGED":
        line += (f" Add a hedge of {f['currency']} {f['action_amount']:,.0f} "
                 f"(about INR {f['action_inr'] / CRORE:.2f} crore).")
    elif f["status"] == "OVER-HEDGED":
        line += (f" Reduce hedges by {f['currency']} {f['action_amount']:,.0f} "
                 f"(about INR {f['action_inr'] / CRORE:.2f} crore).")
    if f["approver"]:
        line += f" Approval needed: {f['approver']}."
    return line


if __name__ == "__main__":
    print(f"FX exposure check as of {AS_OF}\n")
    for f in analyze():
        print(describe(f))
