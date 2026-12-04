"""Try the signed audit trail from the terminal: python audit_demo.py"""
import os

import audit
import crypto_service as cs

audit.DB_FILE = "demo_audit.db"


def fresh_trail():
    if os.path.exists(audit.DB_FILE):
        os.remove(audit.DB_FILE)
    audit.add_record({"finding": "USD receivables 0-90 days", "decision": "approved",
                      "approver_name": "Asha Rao", "approver_role": "Treasury Manager",
                      "reason": "Within policy"})
    audit.add_record({"finding": "GBP receivables 0-90 days", "decision": "approved",
                      "approver_name": "Asha Rao", "approver_role": "Treasury Manager",
                      "reason": "Reduce over-hedge"})
    audit.add_record({"finding": "USD receivables 91-180 days", "decision": "approved",
                      "approver_name": "Vikram Shah", "approver_role": "Head of Treasury",
                      "reason": "First of two approvals"})


def show(title):
    print(title)
    for r in audit.verify_trail():
        print(f"   record {r['id']}: {'OK  ' if r['ok'] else 'FAIL'} - {r['reason']}")
    print()


print("Algorithms in use:", " + ".join(cs.ACTIVE_SUITE))
print("Size of keys and signatures (bytes):")
for name, sizes in cs.size_report().items():
    print(f"   {name:10} public key {sizes['public_key_bytes']:>5}   signature {sizes['signature_bytes']:>5}")
print()

fresh_trail()
show("A) Three approvals recorded, nothing touched:")

audit.simulate_tampering(2)
show("B) Someone edits record 2 in the database:")

fresh_trail()
audit.simulate_tampering(2, fix_hash=True)
show("C) A smarter attacker edits record 2 AND recalculates its hash:")

os.remove(audit.DB_FILE)
