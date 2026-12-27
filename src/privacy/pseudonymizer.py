"""Persistent HMAC-SHA256 pseudonymization with strict domain separation.

Design (docs/PRIVACY_DESIGN.md):
- Full 256-bit (64 uppercase hex chars) HMAC-SHA256 digests — no truncation.
- Domain separation prevents cross-entity token confusion:
  - Patient ID:   PAT_<64-hex HMAC(key, "PAT:" + lower(trim(raw_id)))>
  - Encounter ID: ENC_<64-hex HMAC(key, "ENC:" + lower(trim(raw_encounter)))>
  - Payer ID:     PAY_<64-hex HMAC(key, "PAY:" + lower(trim(raw_payer)))>
  - Audit row:    ROW_<64-hex HMAC(key, "ROW:" + table + ":" + row_num + ":" + reason)>
- Secret key priority:
  1. Environment variable CDP_HMAC_SECRET (hex or base64 or raw UTF-8, >= 32 bytes decoded)
  2. Local ignored file .secrets/hmac_key (generated with secrets.token_bytes(32) on first run)
- The secret key is NEVER written to DuckDB files, JSON reports, logs, or exceptions.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from pathlib import Path

from src.config import DEFAULT_SECRET_KEY_PATH, HMAC_DIGEST_HEX_LEN

MIN_KEY_BYTES = 32
ENV_SECRET_NAME = "CDP_HMAC_SECRET"
DATE_SHIFT_RANGE_DAYS = 365
DATE_SHIFT_CENTER_DAYS = 182


class PrivacyError(RuntimeError):
    """Raised when pseudonymization, key management, or leak scanning fails."""


def _decode_env_secret(raw_secret: str) -> bytes:
    """Decode CDP_HMAC_SECRET from hex, base64, or fall back to raw UTF-8 bytes."""
    cleaned = raw_secret.strip()
    if not cleaned:
        raise PrivacyError(f"{ENV_SECRET_NAME} is set but empty.")

    # Try hex first (e.g., 64 hex chars for 32 bytes)
    if len(cleaned) % 2 == 0:
        try:
            decoded_hex = bytes.fromhex(cleaned)
            if len(decoded_hex) >= MIN_KEY_BYTES:
                return decoded_hex
        except ValueError:
            pass

    # Try standard / URL-safe base64
    try:
        decoded_b64 = base64.b64decode(cleaned, validate=True)
        if len(decoded_b64) >= MIN_KEY_BYTES:
            return decoded_b64
    except (ValueError, base64.binascii.Error):
        pass

    raw_bytes = cleaned.encode("utf-8")
    if len(raw_bytes) < MIN_KEY_BYTES:
        raise PrivacyError(
            f"{ENV_SECRET_NAME} must provide at least {MIN_KEY_BYTES} bytes of entropy."
        )
    return raw_bytes


def load_or_create_hmac_key(key_path: Path = DEFAULT_SECRET_KEY_PATH) -> tuple[bytes, str]:
    """Load the persistent HMAC secret key from env or local key file.

    Returns (key_bytes, source_label) where source_label is strictly safe to log
    and NEVER contains the secret material itself.
    """
    env_val = os.environ.get(ENV_SECRET_NAME)
    if env_val is not None:
        return _decode_env_secret(env_val), f"env:{ENV_SECRET_NAME}"

    key_path = Path(key_path)
    if key_path.exists():
        content = key_path.read_text(encoding="ascii").strip()
        try:
            key_bytes = bytes.fromhex(content)
        except ValueError as exc:
            raise PrivacyError(f"Existing key file is not valid hex: {key_path.name}") from exc
        if len(key_bytes) < MIN_KEY_BYTES:
            raise PrivacyError(f"Existing key file is shorter than {MIN_KEY_BYTES} bytes.")
        return key_bytes, "file:.secrets/hmac_key (existing)"

    key_path.parent.mkdir(parents=True, exist_ok=True)
    new_key = secrets.token_bytes(MIN_KEY_BYTES)
    key_path.write_text(new_key.hex(), encoding="ascii")
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        # Windows NTFS ACLs may ignore POSIX mode bits; ignore cleanly.
        pass
    return new_key, "file:.secrets/hmac_key (generated)"


class Pseudonymizer:
    """Domain-separated HMAC-SHA256 tokenizer."""

    def __init__(self, key: bytes) -> None:
        if len(key) < MIN_KEY_BYTES:
            raise PrivacyError(f"HMAC key must be at least {MIN_KEY_BYTES} bytes.")
        self._key = bytes(key)

    def _digest_hex(self, domain: str, value: str) -> str:
        normalized = value.strip().lower()
        msg = f"{domain}:{normalized}".encode("utf-8")
        digest = hmac.new(self._key, msg, hashlib.sha256).hexdigest().upper()
        return digest[:HMAC_DIGEST_HEX_LEN]

    def patient_token(self, raw_id: str) -> str:
        if not raw_id or not raw_id.strip():
            raise PrivacyError("Cannot pseudonymize blank patient ID.")
        return f"PAT_{self._digest_hex('PAT', raw_id)}"

    def encounter_token(self, raw_encounter: str | None) -> str | None:
        if raw_encounter is None or not raw_encounter.strip():
            return None
        return f"ENC_{self._digest_hex('ENC', raw_encounter)}"

    def payer_token(self, raw_payer: str | None) -> str | None:
        if raw_payer is None or not raw_payer.strip():
            return None
        return f"PAY_{self._digest_hex('PAY', raw_payer)}"

    def row_hmac(self, table_name: str, source_row_number: int, reason_code: str) -> str:
        payload = f"{table_name}:{source_row_number}:{reason_code}"
        return f"ROW_{self._digest_hex('ROW', payload)}"

    def date_shift_offset_days(self, raw_patient_id: str) -> int:
        """Deterministic per-patient day shift in [-182, +182] for optional bonus mode."""
        digest = self._digest_hex("SHIFT", raw_patient_id)
        return (int(digest[:8], 16) % DATE_SHIFT_RANGE_DAYS) - DATE_SHIFT_CENTER_DAYS

    def secret_hex_for_scan_only(self) -> str:
        """Return secret hex strictly for in-memory leak scanning. Never log or persist."""
        return self._key.hex()


def assert_no_collisions(
    entity_label: str,
    raw_to_token: dict[str, str],
) -> None:
    """Abort immediately if two distinct raw identifiers ever map to the same token."""
    distinct_raw = len(raw_to_token)
    distinct_tokens = len(set(raw_to_token.values()))
    if distinct_raw != distinct_tokens:
        raise PrivacyError(
            f"PSEUDONYM_COLLISION detected for {entity_label}: "
            f"distinct_raw={distinct_raw}, distinct_tokens={distinct_tokens}"
        )
