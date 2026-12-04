"""Approval rules as plain code (no AI), based on policies/approval_matrix.md."""

# Higher number = more authority
ROLE_LEVEL = {
    "Treasury Analyst": 0,   # can prepare, can never approve
    "Treasury Manager": 1,
    "Head of Treasury": 2,
    "CFO": 3,
}


def _records_for(finding, records):
    return [r for r in records if r.get("finding_key") == finding["key"]]


def finding_status(finding, records):
    """Where is this out-of-policy item in the approval process?"""
    mine = _records_for(finding, records)
    if any(r["decision"] == "rejected" for r in mine):
        return "REJECTED"
    approved = [r for r in mine if r["decision"] == "approved"]
    needed = finding["approvals_needed"]
    if len(approved) >= needed:
        return "FULLY APPROVED"
    return f"AWAITING APPROVAL ({len(approved)} of {needed} done)"


def check_approval(finding, name, role, decision, reason, records):
    """Return an error message, or None if this approval is allowed."""
    name = name.strip()
    if not name:
        return "Please enter your name."
    if not reason.strip():
        return "Please give a reason."
    if finding_status(finding, records) in ("REJECTED", "FULLY APPROVED"):
        return "This item has already been decided."
    if ROLE_LEVEL[role] < ROLE_LEVEL[finding["required_role"]]:
        return (f"A {role} cannot decide this item. "
                f"It needs a {finding['required_role']} or higher.")
    if decision == "approved":
        earlier = [
            r["approver_name"].strip().lower()
            for r in _records_for(finding, records)
            if r["decision"] == "approved"
        ]
        if name.lower() in earlier:
            return ("Segregation of duties: the same person cannot give "
                    "both approvals.")
    return None
