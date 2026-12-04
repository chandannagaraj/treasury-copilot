"""Tamper-evident audit trail.

Every approval is stored as a record that is
  1. chained to the previous record (hash chain), and
  2. digitally signed (post-quantum ML-DSA-65 + classical Ed25519).
Changing any stored record later breaks the chain and the signatures.
"""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

import crypto_service as cs

DB_FILE = os.environ.get("AUDIT_DB", "audit.db")


@contextmanager
def _connect():
    """Open the database, save changes, and ALWAYS close it afterwards.

    (Windows will not let you delete or move a database file that a
    program still holds open, so closing matters.)
    """
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_json TEXT NOT NULL,
                record_hash TEXT NOT NULL,
                signatures TEXT NOT NULL,
                key_id TEXT NOT NULL
            )
            """
        )
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def add_record(data: dict) -> int:
    with _connect() as conn:
        last = conn.execute(
            "SELECT record_hash FROM audit_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
        prev_hash = last["record_hash"] if last else "GENESIS"

        record = {
            "data": data,
            "prev_hash": prev_hash,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        record_bytes = cs.canonical_json(record)
        cur = conn.execute(
            "INSERT INTO audit_log (record_json, record_hash, signatures, key_id) "
            "VALUES (?, ?, ?, ?)",
            (
                record_bytes.decode("utf-8"),
                cs.sha256_hex(record_bytes),
                json.dumps(cs.sign_all(record_bytes)),
                cs.key_id(),
            ),
        )
        return cur.lastrowid


def list_records():
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
    out = []
    for r in rows:
        rec = json.loads(r["record_json"])
        out.append({"id": r["id"], "timestamp": rec["timestamp"], **rec["data"]})
    return out


def verify_trail():
    """Check every record. Returns a list of {id, ok, reason}."""
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()

    results = []
    expected_prev = "GENESIS"
    for r in rows:
        record_bytes = r["record_json"].encode("utf-8")
        rec = json.loads(r["record_json"])

        if cs.sha256_hex(record_bytes) != r["record_hash"]:
            ok, reason = False, "record content was changed (hash mismatch)"
        elif rec["prev_hash"] != expected_prev:
            ok, reason = False, "chain broken (a record was removed or reordered)"
        else:
            ok, reason = cs.verify_all(record_bytes, json.loads(r["signatures"]))

        results.append({"id": r["id"], "ok": ok, "reason": reason})
        expected_prev = r["record_hash"]
    return results


def get_raw(record_id: int) -> dict:
    """DEMO ONLY: the stored text of one record, exactly as in the database file."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT record_json, record_hash FROM audit_log WHERE id = ?", (record_id,)
        ).fetchone()
    return {"record_json": row["record_json"], "record_hash": row["record_hash"]}


def restore_raw(record_id: int, record_json: str, record_hash: str):
    """DEMO ONLY: put a record back exactly as it was before the attack."""
    with _connect() as conn:
        conn.execute(
            "UPDATE audit_log SET record_json = ?, record_hash = ? WHERE id = ?",
            (record_json, record_hash, record_id),
        )


def simulate_tampering(record_id: int, fix_hash: bool = False,
                       new_name: str = "Someone Else"):
    """DEMO ONLY: change a stored record behind the system's back.

    Imitates an attacker who opens the database file directly and swaps
    the approver's name. fix_hash=True imitates a smarter attacker who also
    recalculates the record's hash. The signatures still catch it.
    """
    with _connect() as conn:
        row = conn.execute(
            "SELECT record_json FROM audit_log WHERE id = ?", (record_id,)
        ).fetchone()
        rec = json.loads(row["record_json"])
        rec["data"]["approver_name"] = new_name
        new_bytes = cs.canonical_json(rec)
        conn.execute(
            "UPDATE audit_log SET record_json = ? WHERE id = ?",
            (new_bytes.decode("utf-8"), record_id),
        )
        if fix_hash:
            conn.execute(
                "UPDATE audit_log SET record_hash = ? WHERE id = ?",
                (cs.sha256_hex(new_bytes), record_id),
            )
