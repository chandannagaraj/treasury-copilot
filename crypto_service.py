"""ALL cryptography in the app lives in this one file ("crypto agility").

To change which algorithms are used, edit ACTIVE_SUITE below. Nothing else
in the app needs to change.

DEMO NOTE: private keys are stored in the local 'keys' folder so the demo
works. A real system would keep them in a managed key vault or an HSM.
"""
import hashlib
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa

KEY_DIR = Path(os.environ.get("KEY_DIR", "keys"))

# Domain separation: a signature made for this app cannot be replayed elsewhere.
CONTEXT = b"treasury-copilot-approval-v1"


class MlDsa65:
    """Post-quantum signatures (NIST FIPS 204)."""
    name = "ML-DSA-65"

    def __init__(self):
        KEY_DIR.mkdir(parents=True, exist_ok=True)
        seed_file = KEY_DIR / "mldsa65_seed.bin"
        if seed_file.exists():
            self._key = mldsa.MLDSA65PrivateKey.from_seed_bytes(seed_file.read_bytes())
        else:
            self._key = mldsa.MLDSA65PrivateKey.generate()
            seed_file.write_bytes(self._key.private_bytes_raw())

    def sign(self, data: bytes) -> bytes:
        return self._key.sign(data, CONTEXT)

    def verify(self, signature: bytes, data: bytes) -> bool:
        try:
            self._key.public_key().verify(signature, data, CONTEXT)
            return True
        except InvalidSignature:
            return False

    def public_bytes(self) -> bytes:
        return self._key.public_key().public_bytes_raw()


class Ed25519Signer:
    """Classical signatures. Fast and small, but a large quantum computer could break them."""
    name = "Ed25519"

    def __init__(self):
        KEY_DIR.mkdir(parents=True, exist_ok=True)
        key_file = KEY_DIR / "ed25519_private.bin"
        if key_file.exists():
            self._key = ed25519.Ed25519PrivateKey.from_private_bytes(key_file.read_bytes())
        else:
            self._key = ed25519.Ed25519PrivateKey.generate()
            key_file.write_bytes(self._key.private_bytes_raw())

    def sign(self, data: bytes) -> bytes:
        return self._key.sign(data)

    def verify(self, signature: bytes, data: bytes) -> bool:
        try:
            self._key.public_key().verify(signature, data)
            return True
        except InvalidSignature:
            return False

    def public_bytes(self) -> bytes:
        return self._key.public_key().public_bytes_raw()


ALGORITHMS = {"ML-DSA-65": MlDsa65, "Ed25519": Ed25519Signer}

# HYBRID: every new record gets BOTH signatures. If one algorithm is ever
# broken, the other still protects the record.
ACTIVE_SUITE = ["ML-DSA-65", "Ed25519"]

_loaded = {}


def _signer(name):
    if name not in _loaded:
        _loaded[name] = ALGORITHMS[name]()
    return _loaded[name]


def canonical_json(obj) -> bytes:
    """The same data always becomes exactly the same bytes."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sign_all(data: bytes) -> dict:
    return {name: _signer(name).sign(data).hex() for name in ACTIVE_SUITE}


def verify_all(data: bytes, signatures: dict):
    """Return (ok, reason). Every signature stored with the record must be valid."""
    if not signatures:
        return False, "no signatures"
    for name, sig_hex in signatures.items():
        if name not in ALGORITHMS:
            return False, f"unknown algorithm {name}"
        if not _signer(name).verify(bytes.fromhex(sig_hex), data):
            return False, f"{name} signature is INVALID"
    return True, "all signatures valid"


def key_id() -> str:
    """Short fingerprint of the post-quantum public key."""
    return sha256_hex(_signer("ML-DSA-65").public_bytes())[:16]


def size_report() -> dict:
    """Key and signature sizes in bytes: the price of post-quantum security."""
    sample = b"size check"
    return {
        name: {
            "public_key_bytes": len(_signer(name).public_bytes()),
            "signature_bytes": len(_signer(name).sign(sample)),
        }
        for name in ALGORITHMS
    }
