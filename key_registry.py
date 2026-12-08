"""Trusted key registry for signed V2 QRs.

Problem: a V2 signature proves "whoever holds the private key signed
this" — but there is no record of WHICH keys are trusted, when they
expire, or how to kill one. If a private key leaks, every image signed
with it stays "valid" forever.

This module is the first, backwards-compatible step: a small JSON file
(`keys.json`) listing trusted public keys, with expiry and revocation.
Verification (`verify_signed.py`) consults it only when asked
(`--registry` / `registry=`); with no registry, verification behaves
exactly as before, so every existing QR keeps verifying.

Registry file format (keys.json):
    {
      "keys": [
        {
          "key_id": "demo-2026-12",          // short human id
          "owner": "qr-photo-consistency demo",
          "fingerprint": "91f86f36...",      // sha256 of the public-key DER
          "public_key": "-----BEGIN PUBLIC KEY-----\\n...",  // optional, PEM text
          "created": "2026-12-08",           // ISO date
          "expires": "2027-12-08",           // ISO date, or null = no expiry
          "status": "active"                 // "active" | "revoked"
        }
      ]
    }

A key is identified by its fingerprint: SHA-256 of the public key's
DER encoding (the same bytes `cryptography` loads from a PEM file).
`key_id` is the human handle; `fingerprint` is the cryptographic
identity. Either can be used to look a key up.

Semantics (see SIGNED_V2.md for the full design):
- Unknown key (not in the registry): WARN and allow. Old QRs were
  signed before any registry existed; rejecting them would break
  every QR already out in the world. The warning line is printed so
  the gap is visible, not silent.
- Expired key (today > expires) or revoked key: REJECT — verify
  returns FAKE ("signing key expired" / "signing key revoked").
  A leaked key must stop working the moment it is revoked.
- No registry supplied at all: no key check, behaviour unchanged.

Usage:
    python3 key_registry.py --registry keys.json list
    python3 key_registry.py --registry keys.json revoke demo-2026-12
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

DEFAULT_REGISTRY = Path(__file__).parent / "keys.json"


def key_fingerprint(public_key) -> str:
    """SHA-256 hex of a public key's DER encoding.

    Accepts a cryptography public-key object, PEM bytes/str, or a
    pathlib.Path to a PEM file.
    """
    from cryptography.hazmat.primitives import serialization

    if isinstance(public_key, (str, bytes)):
        data = public_key.encode("utf-8") if isinstance(public_key, str) else public_key
        if data.strip().startswith(b"-----BEGIN"):
            key = serialization.load_pem_public_key(data)
        else:  # raw DER bytes
            key = serialization.load_der_public_key(data)
    elif isinstance(public_key, Path):
        key = serialization.load_pem_public_key(public_key.read_bytes())
    else:  # already a key object
        key = public_key
    der = key.public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return hashlib.sha256(der).hexdigest()


def load_registry(path=None) -> dict:
    """Load a registry file; returns {"keys": [...]}.

    `path` may be a file path, or an already-loaded registry dict
    (returned unchanged). A missing file means an empty registry —
    no keys trusted, nothing rejected, unknown keys warn-and-allow.
    """
    if path is None:
        path = DEFAULT_REGISTRY
    if isinstance(path, dict):
        return path
    path = Path(path)
    if not path.exists():
        return {"keys": []}
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or not isinstance(data.get("keys", []), list):
        raise ValueError(f"Bad registry file (expected {{\"keys\": [...]}}): {path}")
    return data


def save_registry(registry: dict, path=None) -> Path:
    """Write a registry dict back to its JSON file."""
    path = Path(path) if path is not None else DEFAULT_REGISTRY
    path.write_text(json.dumps(registry, indent=2) + "\n")
    return path


def get_key(registry: dict, key_id: str | None = None,
            fingerprint: str | None = None) -> dict | None:
    """Find one registry entry by key_id and/or fingerprint.

    With both given they must match the same entry. Fingerprints
    compare case-insensitively; a short prefix also matches when it
    is unambiguous (handy on the command line).
    """
    candidates = list(registry.get("keys", []))
    if key_id is not None:
        candidates = [k for k in candidates if k.get("key_id") == key_id]
    if fingerprint is not None:
        fp = fingerprint.lower()
        def _match(entry: dict) -> bool:
            entry_fp = str(entry.get("fingerprint", "")).lower()
            if entry_fp == fp:
                return True
            if len(fp) >= 8 and entry_fp.startswith(fp):
                return True
            return False
        candidates = [k for k in candidates if _match(k)]
    if len(candidates) > 1:
        raise ValueError(f"Ambiguous key lookup: {len(candidates)} entries match")
    return candidates[0] if candidates else None


def is_key_usable(registry: dict, key_id: str | None = None,
                  fingerprint: str | None = None,
                  today: date | None = None) -> tuple[bool, str]:
    """Is this key trusted right now? Returns (usable, reason).

    Checks, in order: the key exists in the registry, its status is
    "active" (not revoked), and it has not passed its expiry date.
    `today` is injectable so tests can pin the date.
    """
    today = today or date.today()
    entry = get_key(registry, key_id=key_id, fingerprint=fingerprint)
    if entry is None:
        return False, "key not in registry"
    if entry.get("status") != "active":
        return False, f"key {entry.get('key_id')} is {entry.get('status')}"
    expires = entry.get("expires")
    if expires:
        try:
            expiry = date.fromisoformat(str(expires))
        except ValueError:
            return False, f"key {entry.get('key_id')} has an invalid expiry date: {expires}"
        if today > expiry:
            return False, f"key {entry.get('key_id')} expired on {expires}"
    return True, ""


def revoke_key(registry: dict, key_id: str) -> dict:
    """Mark a key revoked in the in-memory registry; returns the entry.

    Does NOT write the file — call save_registry() to persist, or use
    the CLI (`key_registry.py revoke <key_id>`), which saves.
    """
    entry = get_key(registry, key_id=key_id)
    if entry is None:
        raise KeyError(f"key not in registry: {key_id}")
    entry["status"] = "revoked"
    return entry


def check_public_key(public_key_path, registry=None,
                     key_id: str | None = None,
                     today: date | None = None) -> tuple[str, dict | None, str]:
    """Check a verification public key against the registry.

    Returns (verdict, entry, reason) where verdict is one of:
    - "usable":   key is in the registry, active, not expired.
    - "unknown":  key is NOT in the registry (warn-and-allow).
    - "revoked":  key is in the registry but revoked -> reject.
    - "expired":  key is in the registry but past expiry -> reject.
    `registry` may be a path, a dict, or None (no registry -> the
    caller should skip the check entirely; this returns "unknown").
    """
    if registry is None:
        return "unknown", None, "no registry supplied"
    registry = load_registry(registry)
    fingerprint = key_fingerprint(Path(public_key_path))
    entry = get_key(registry, key_id=key_id, fingerprint=fingerprint)
    if entry is None:
        return "unknown", None, "key not in registry"
    usable, reason = is_key_usable(registry, key_id=entry.get("key_id"),
                                   today=today)
    if usable:
        return "usable", entry, ""
    if entry.get("status") == "revoked":
        return "revoked", entry, reason
    return "expired", entry, reason


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage the trusted key registry")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY),
                        help="Registry JSON file (default: keys.json)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="List registered keys and their status")
    revoke = sub.add_parser("revoke", help="Revoke a key by key_id")
    revoke.add_argument("key_id")
    args = parser.parse_args()

    registry = load_registry(args.registry)
    if args.command == "list":
        if not registry.get("keys"):
            print("Registry is empty (no keys trusted).")
            return
        for entry in registry["keys"]:
            usable, reason = is_key_usable(registry, key_id=entry.get("key_id"))
            state = "usable" if usable else reason
            print(f"{entry.get('key_id')}: owner={entry.get('owner')}, "
                  f"status={entry.get('status')}, expires={entry.get('expires')}, "
                  f"fingerprint={str(entry.get('fingerprint', ''))[:16]}..., {state}")
    elif args.command == "revoke":
        entry = revoke_key(registry, args.key_id)
        save_registry(registry, args.registry)
        print(f"Revoked key {entry.get('key_id')} "
              f"({str(entry.get('fingerprint', ''))[:16]}...) — saved to {args.registry}")
        print("Images signed with this key will now verify as FAKE.")


if __name__ == "__main__":
    main()
