import json
import os
from pathlib import Path

import streamlit as st

import approval_rules as ar
import audit
import crypto_service as cs
import exposure
from fx_graph import fx_app
from rag import answer_policy_question

st.set_page_config(page_title="Treasury Copilot", page_icon="🏦", layout="wide")

WORD_FOR = {"receivable": "receivables", "payable": "payables"}


# ---------------------------------------------------------------
# Page 1: FX exposure check and approvals
# ---------------------------------------------------------------
def fx_page():
    st.title("FX exposure check")
    st.caption(
        "Numbers are calculated by code. The AI only writes the summary. "
        "A human approves every action, and every decision is signed."
    )

    if st.button("Run exposure check", type="primary"):
        try:
            with st.spinner("Checking exposures against the policy..."):
                st.session_state["fx_result"] = fx_app.invoke({})
        except Exception as e:
            st.error(f"Something went wrong: {e}")

    result = st.session_state.get("fx_result")
    if not result:
        st.info("Click 'Run exposure check' to start.")
        return

    records = audit.list_records()
    findings, actions = result["findings"], result["actions"]
    statuses = {f["key"]: ar.finding_status(f, records) for f in actions}
    decided = sum(1 for s in statuses.values() if s in ("FULLY APPROVED", "REJECTED"))

    c1, c2, c3 = st.columns(3)
    c1.metric("Exposure buckets checked", len(findings))
    c2.metric("Outside policy", len(actions))
    c3.metric("Decided so far", f"{decided} of {len(actions)}")

    st.subheader(result["headline"])
    st.info(result["summary"])
    st.caption("Written by AI from the calculated facts. Always check it against the table below.")

    st.subheader("Calculated by code")
    st.dataframe(
        [
            {
                "Currency": f["currency"],
                "Type": WORD_FOR[f["type"]],
                "Due in": f["bucket"],
                "Exposure": f"{f['exposure']:,.0f}",
                "Hedged": f"{f['hedged']:,.0f}",
                "Hedge ratio": "n/a" if f["ratio"] is None else f"{f['ratio']:.0%}",
                "Policy range": f"{f['min_ratio']:.0%} to {f['max_ratio']:.0%}",
                "Status": f["status"],
            }
            for f in findings
        ],
        hide_index=True,
    )

    st.subheader("Actions needing approval")
    if not actions:
        st.success("Everything is within policy. No action needed.")
    for f in actions:
        status = statuses[f["key"]]
        with st.container(border=True):
            st.markdown(
                f"**{f['currency']} {WORD_FOR[f['type']]} due in {f['bucket']}**: {f['status']}"
            )
            st.write(exposure.describe(f))
            st.caption(f"Required approver: {f['approver']}")
            st.markdown(f"**Approval status:** {status}")

            if status.startswith("AWAITING"):
                with st.form(f"form_{f['key']}"):
                    name = st.text_input("Your name")
                    role = st.selectbox("Your role", list(ar.ROLE_LEVEL))
                    decision = st.radio("Decision", ["approved", "rejected"], horizontal=True)
                    reason = st.text_input("Reason")
                    submitted = st.form_submit_button("Sign and record decision")
                if submitted:
                    error = ar.check_approval(f, name, role, decision, reason, records)
                    if error:
                        st.error(error)
                    else:
                        audit.add_record({
                            "finding_key": f["key"],
                            "finding": f"{f['currency']} {WORD_FOR[f['type']]} due in {f['bucket']} ({f['status']})",
                            "action_inr": f["action_inr"],
                            "decision": decision,
                            "approver_name": name.strip(),
                            "approver_role": role,
                            "reason": reason.strip(),
                        })
                        st.rerun()


# ---------------------------------------------------------------
# Page 2: Policy Q&A (RAG)
# ---------------------------------------------------------------
def policy_page():
    st.title("Policy Q&A")
    st.caption("Answers come only from the sample policy documents, with the source named.")
    question = st.text_input(
        "Ask a question about the treasury policies",
        placeholder="e.g. Who can approve a transaction of INR 6 crore?",
    )
    if st.button("Ask", type="primary") and question.strip():
        try:
            with st.spinner("Searching the policies..."):
                res = answer_policy_question(question.strip())
        except Exception as e:
            st.error(f"Something went wrong: {e}")
            return
        if res["found"]:
            st.success("Answer found in the policy")
            st.write(res["answer"])
            if res["sources"]:
                st.caption("Source: " + ", ".join(res["sources"]))
        else:
            st.warning("The policy documents do not cover this question.")
            st.write(res["answer"])
        with st.expander("Policy excerpts the AI was shown"):
            for e in res["excerpts"]:
                st.markdown(f"**{e['source']}**")
                st.text(e["text"])


# ---------------------------------------------------------------
# Page 3: Audit trail (signed, tamper-evident)
# ---------------------------------------------------------------
def audit_page():
    st.title("Audit trail")
    st.caption(
        "Each decision is chained to the one before it and signed with a post-quantum "
        "signature (ML-DSA-65) and a classical one (Ed25519)."
    )
    records = audit.list_records()
    if not records:
        st.info("No decisions recorded yet. Approve something on the FX exposure page.")
        return

    st.dataframe(
        [
            {
                "ID": r["id"],
                "Time (UTC)": r["timestamp"],
                "Item": r.get("finding", ""),
                "Decision": r.get("decision", ""),
                "By": r.get("approver_name", ""),
                "Role": r.get("approver_role", ""),
                "Reason": r.get("reason", ""),
            }
            for r in records
        ],
        hide_index=True,
    )

    if st.button("Verify audit trail", type="primary"):
        results = audit.verify_trail()
        bad = [r for r in results if not r["ok"]]
        if bad:
            st.error(f"{len(bad)} of {len(results)} records FAILED verification.")
        else:
            st.success(f"All {len(results)} records verified: chain intact, signatures valid.")
        st.dataframe(
            [
                {
                    "Record": r["id"],
                    "Result": "OK" if r["ok"] else "FAILED",
                    "Detail": r["reason"],
                }
                for r in results
            ],
            hide_index=True,
        )


# ---------------------------------------------------------------
# Page 4: Security demo (play the attacker)
# ---------------------------------------------------------------
def security_page():
    st.title("Security demo: attack the audit trail")
    st.caption(
        "The app has no button to edit or delete a decision. This page plays someone who "
        "bypasses the app and edits the database file directly (a rogue administrator, "
        "or malware). Can the system tell?"
    )
    records = audit.list_records()
    if not records:
        st.info("No decisions recorded yet. Approve something on the FX exposure page first.")
        return
    attacks = st.session_state.setdefault("attacks", {})

    st.subheader("Step 1. What the database says now")
    st.dataframe(
        [
            {
                "ID": r["id"],
                "Item": r.get("finding", ""),
                "Decision": r.get("decision", ""),
                "Approved by": r.get("approver_name", ""),
                "Tampered": "YES" if r["id"] in attacks else "",
            }
            for r in records
        ],
        hide_index=True,
    )

    st.subheader("Step 2. Launch the attack")
    c1, c2 = st.columns(2)
    record_id = c1.selectbox("Record to attack", [r["id"] for r in records])
    forged_name = c2.text_input("Forge the approver's name as", value="Rahul (forged)")
    attacker = st.radio(
        "Attacker skill",
        [
            "Basic: edits the record only",
            "Skilled: edits the record AND recalculates its hash",
        ],
    )
    if st.button("Launch attack", type="primary"):
        if record_id not in attacks:
            attacks[record_id] = audit.get_raw(record_id)
        audit.simulate_tampering(
            record_id, fix_hash=attacker.startswith("Skilled"),
            new_name=forged_name.strip() or "Someone Else",
        )
        st.rerun()

    if attacks:
        st.error(
            "The database file was changed directly. The app took no part in it and "
            "gave no warning. Step 1 now shows the forged name."
        )

    st.subheader("Step 3. Can the system tell?")
    if st.button("Run integrity check"):
        results = audit.verify_trail()
        bad = [r for r in results if not r["ok"]]
        if bad:
            st.error(f"Attack detected: {len(bad)} of {len(results)} records FAILED.")
        else:
            st.success("Nothing wrong found. (Launch an attack first to see it fail.)")
        st.dataframe(
            [
                {"Record": r["id"], "Result": "OK" if r["ok"] else "FAILED", "Why": r["reason"]}
                for r in results
            ],
            hide_index=True,
        )
        st.markdown(
            "**Why the skilled attacker still fails:** a hash needs no secret, so anyone "
            "can recalculate it. A signature needs the private key, which the attacker "
            "does not have. ML-DSA-65 is designed so that even a quantum computer cannot "
            "forge it."
        )

    if attacks and st.button("Undo the attack (restore original records)"):
        for rid, raw in attacks.items():
            audit.restore_raw(rid, raw["record_json"], raw["record_hash"])
        attacks.clear()
        st.rerun()


# ---------------------------------------------------------------
# Page 5: Crypto inventory (CBOM)
# ---------------------------------------------------------------
def crypto_page():
    st.title("Crypto inventory (CBOM)")
    st.caption("A list of the cryptography this app uses and whether it is quantum-safe.")
    bom = json.loads(Path("crypto-bom.json").read_text(encoding="utf-8"))

    quantum_label = {True: "Yes", False: "No"}
    st.dataframe(
        [
            {
                "Component": a["component"],
                "Algorithm": a["algorithm"],
                "Standard": a["standard"],
                "Quantum-safe": quantum_label.get(a["quantum_safe"], "Unknown"),
                "Notes": a["notes"],
            }
            for a in bom["assets"]
        ],
        hide_index=True,
    )

    st.subheader("Crypto agility")
    st.write(bom["crypto_agility"])

    st.subheader("Key and signature sizes (bytes)")
    st.dataframe(
        [
            {
                "Algorithm": name,
                "Public key": s["public_key_bytes"],
                "Signature": s["signature_bytes"],
            }
            for name, s in cs.size_report().items()
        ],
        hide_index=True,
    )

    st.subheader("Known limitations")
    for item in bom["known_limitations"]:
        st.markdown(f"- {item}")


# ---------------------------------------------------------------
# Sidebar + page switch
# ---------------------------------------------------------------
st.sidebar.title("🏦 Treasury Copilot")
st.sidebar.caption("Demo project. All data is made up.")
page = st.sidebar.radio(
    "Go to", ["FX exposure", "Policy Q&A", "Audit trail", "Security demo", "Crypto inventory"]
)
st.sidebar.divider()
if st.sidebar.button("Reset demo (clears audit trail)"):
    if os.path.exists(audit.DB_FILE):
        os.remove(audit.DB_FILE)
    st.session_state.pop("fx_result", None)
    st.session_state.pop("attacks", None)
    st.rerun()

if page == "FX exposure":
    fx_page()
elif page == "Policy Q&A":
    policy_page()
elif page == "Audit trail":
    audit_page()
elif page == "Security demo":
    security_page()
else:
    crypto_page()
