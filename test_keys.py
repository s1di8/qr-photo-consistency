"""Tests for the key registry (key_registry.py + verify wiring).

Design under test (see SIGNED_V2.md, "Key registry"):
- Active key in the registry -> verifies as before (REAL).
- Revoked or expired key -> FAKE ("signing key revoked/expired").
- Unknown key (not in the registry) -> WARN and allow (REAL).
  Justification: old QRs were signed before any registry existed;
  rejecting them would break every QR already out in the world.
  The warning line makes the gap visible, not silent.
- No registry supplied at all -> no key check, behaviour unchanged.

Run:  python3 test_keys.py
"""
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from key_registry import (
    check_public_key,
    get_key,
    is_key_usable,
    key_fingerprint,
    load_registry,
    revoke_key,
)
from sign_qr import build_signed_qr
from verify_signed import verify

FIX = ROOT / "test_fixtures"
JIMBARAN = FIX / "jimbaran-2016-real.jpg"


def make_keypair(folder: Path, name: str):
    """Generate an Ed25519 keypair, return (private_key_obj, pub_path)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
    )

    key = Ed25519PrivateKey.generate()
    pub = folder / f"{name}.pem"
    pub.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    return key, pub


def entry(key_id, pub_path, status="active", expires="2027-12-08"):
    return {
        "key_id": key_id,
        "owner": f"test key {key_id}",
        "fingerprint": key_fingerprint(pub_path),
        "created": "2026-12-08",
        "expires": expires,
        "status": status,
    }


class TestKeyRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.active_key, cls.active_pub = make_keypair(cls.tmp, "active")
        cls.revoked_key, cls.revoked_pub = make_keypair(cls.tmp, "revoked")
        cls.expired_key, cls.expired_pub = make_keypair(cls.tmp, "expired")
        cls.unknown_key, cls.unknown_pub = make_keypair(cls.tmp, "unknown")
        cls.registry = {"keys": [
            entry("test-active", cls.active_pub),
            entry("test-revoked", cls.revoked_pub, status="revoked"),
            entry("test-expired", cls.expired_pub, expires="2020-01-01"),
        ]}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _sign(self, image, key):
        # Time 22:00 matches the dark Jimbaran silhouette's NIGHT_PM
        # time-of-day; a daytime override would fail the V1 timestamp
        # check for reasons that have nothing to do with keys.
        return build_signed_qr(image, key, overrides={
            "device": "RMX750", "date": "07122026", "time": "2200",
        })

    # --- registry functions ---

    def test_get_key_by_id_and_fingerprint(self):
        found = get_key(self.registry, key_id="test-active")
        self.assertEqual(found["owner"], "test key test-active")
        found = get_key(self.registry,
                        fingerprint=key_fingerprint(self.active_pub))
        self.assertEqual(found["key_id"], "test-active")
        self.assertIsNone(get_key(self.registry, key_id="no-such-key"))

    def test_is_key_usable_active(self):
        usable, reason = is_key_usable(self.registry, key_id="test-active")
        self.assertTrue(usable, reason)

    def test_is_key_usable_revoked(self):
        usable, reason = is_key_usable(self.registry, key_id="test-revoked")
        self.assertFalse(usable)
        self.assertIn("revoked", reason)

    def test_is_key_usable_expired(self):
        usable, reason = is_key_usable(self.registry, key_id="test-expired")
        self.assertFalse(usable)
        self.assertIn("expired", reason)

    def test_is_key_usable_expiry_boundary(self):
        # Usable ON the expiry date, not the day after.
        reg = {"keys": [entry("edge", self.active_pub, expires="2026-12-10")]}
        self.assertTrue(is_key_usable(reg, key_id="edge",
                                      today=date(2026, 12, 10))[0])
        self.assertFalse(is_key_usable(reg, key_id="edge",
                                       today=date(2026, 12, 11))[0])

    def test_revoke_key_flips_status(self):
        reg = {"keys": [entry("to-revoke", self.active_pub)]}
        self.assertTrue(is_key_usable(reg, key_id="to-revoke")[0])
        revoked = revoke_key(reg, "to-revoke")
        self.assertEqual(revoked["status"], "revoked")
        self.assertFalse(is_key_usable(reg, key_id="to-revoke")[0])
        with self.assertRaises(KeyError):
            revoke_key(reg, "no-such-key")

    def test_check_public_key_verdicts(self):
        self.assertEqual(check_public_key(self.active_pub, self.registry)[0],
                         "usable")
        self.assertEqual(check_public_key(self.revoked_pub, self.registry)[0],
                         "revoked")
        self.assertEqual(check_public_key(self.expired_pub, self.registry)[0],
                         "expired")
        self.assertEqual(check_public_key(self.unknown_pub, self.registry)[0],
                         "unknown")

    def test_repo_keys_json_trusts_demo_key(self):
        # keys.json ships the real demo-key fingerprint (public info).
        registry = load_registry(ROOT / "keys.json")
        status, found, _ = check_public_key(ROOT / "demo/demo_public.pem",
                                            registry)
        self.assertEqual(status, "usable")
        self.assertEqual(found["key_id"], "demo-2026-12")

    # --- verify() wiring ---

    def test_active_key_verifies_real(self):
        info = self._sign(JIMBARAN, self.active_key)
        result = verify(JIMBARAN, info["qr"], self.active_pub,
                        registry=self.registry)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertEqual(result["key_status"], "usable")
        self.assertEqual(result["key_id"], "test-active")

    def test_revoked_key_is_fake(self):
        info = self._sign(JIMBARAN, self.revoked_key)
        result = verify(JIMBARAN, info["qr"], self.revoked_pub,
                        registry=self.registry)
        self.assertEqual(result["integrity"], "FAKE", result["lines"])
        self.assertEqual(result["key_status"], "revoked")
        self.assertIn("revoked", result["reason"])

    def test_expired_key_is_fake(self):
        info = self._sign(JIMBARAN, self.expired_key)
        result = verify(JIMBARAN, info["qr"], self.expired_pub,
                        registry=self.registry)
        self.assertEqual(result["integrity"], "FAKE", result["lines"])
        self.assertEqual(result["key_status"], "expired")
        self.assertIn("expired", result["reason"])

    def test_unknown_key_warns_and_allows(self):
        # Backwards compatibility: a key predating the registry still
        # verifies, but the gap is printed, not silent.
        info = self._sign(JIMBARAN, self.unknown_key)
        result = verify(JIMBARAN, info["qr"], self.unknown_pub,
                        registry=self.registry)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertEqual(result["key_status"], "unknown")
        self.assertIn("NOT in the registry", "\n".join(result["lines"]))

    def test_no_registry_behaves_as_before(self):
        info = self._sign(JIMBARAN, self.active_key)
        result = verify(JIMBARAN, info["qr"], self.active_pub)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertEqual(result["key_status"], "unchecked")

    def test_key_id_pin_match_verifies(self):
        info = self._sign(JIMBARAN, self.active_key)
        result = verify(JIMBARAN, info["qr"], self.active_pub,
                        registry=self.registry, key_id="test-active")
        self.assertEqual(result["integrity"], "REAL", result["lines"])

    def test_key_id_pin_mismatch_is_fake(self):
        # QR signed by the active key, but the caller expected the
        # revoked key's id -> a different signer than expected.
        info = self._sign(JIMBARAN, self.active_key)
        result = verify(JIMBARAN, info["qr"], self.active_pub,
                        registry=self.registry, key_id="test-revoked")
        self.assertEqual(result["integrity"], "FAKE", result["lines"])
        self.assertIn("does not match", result["reason"])

    def test_registry_check_runs_after_signature(self):
        # A tampered QR signed by a revoked key is FAKE for the
        # signature, not for the key — forgery is caught first.
        info = self._sign(JIMBARAN, self.revoked_key)
        parts = info["qr"].split("|")
        parts[11] = "RL"  # rewrite the recorded AI label
        tampered = "|".join(parts)
        result = verify(JIMBARAN, tampered, self.revoked_pub,
                        registry=self.registry)
        self.assertEqual(result["integrity"], "FAKE")
        self.assertIn("invalid signature", result["reason"])

    # --- sign_qr.py wiring: metadata only, QR string unchanged ---

    def test_sign_records_key_id_without_changing_qr(self):
        plain = self._sign(JIMBARAN, self.active_key)
        with_registry = build_signed_qr(
            JIMBARAN, self.active_key,
            overrides={"device": "RMX750", "date": "07122026", "time": "2200"},
            registry=self.registry)
        self.assertEqual(with_registry["qr"], plain["qr"],
                         "registry must not change the QR string")
        self.assertEqual(with_registry["key_id"], "test-active")
        self.assertEqual(with_registry["key_fingerprint"],
                         key_fingerprint(self.active_pub))
        self.assertIsNone(plain["key_id"])
        self.assertIsNone(plain["key_fingerprint"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
