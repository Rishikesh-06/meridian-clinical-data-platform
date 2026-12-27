"""Unit tests for Phase 5 pseudonymization and de-identification helpers."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from src.privacy.deidentify import (
    age_band,
    coverage_band,
    exact_age_years,
    expense_band,
    group_race,
)
from src.privacy.pseudonymizer import (
    PrivacyError,
    Pseudonymizer,
    assert_no_collisions,
    load_or_create_hmac_key,
)


def test_pseudonymizer_determinism_and_domain_separation() -> None:
    key = bytes.fromhex("ab" * 32)
    p = Pseudonymizer(key)
    raw = "550e8400-e29b-41d4-a716-446655440000"

    pat1 = p.patient_token(raw)
    pat2 = p.patient_token(f"  {raw.upper()}  ")
    enc = p.encounter_token(raw)
    pay = p.payer_token(raw)

    assert pat1 == pat2
    assert pat1.startswith("PAT_") and len(pat1) == 68
    assert enc is not None and enc.startswith("ENC_") and len(enc) == 68
    assert pay is not None and pay.startswith("PAY_") and len(pay) == 68
    # Same raw ID under different domains must produce completely different digests
    assert pat1[4:] != enc[4:]
    assert pat1[4:] != pay[4:]
    assert enc[4:] != pay[4:]


def test_pseudonymizer_different_keys_unlinkable() -> None:
    raw = "11111111-2222-3333-4444-555555555555"
    p1 = Pseudonymizer(bytes.fromhex("01" * 32))
    p2 = Pseudonymizer(bytes.fromhex("02" * 32))
    assert p1.patient_token(raw) != p2.patient_token(raw)


def test_pseudonymizer_rejects_short_key_and_blank_patient() -> None:
    with pytest.raises(PrivacyError):
        Pseudonymizer(b"too-short")
    p = Pseudonymizer(bytes.fromhex("cd" * 32))
    with pytest.raises(PrivacyError):
        p.patient_token("   ")
    assert p.encounter_token(None) is None
    assert p.payer_token("") is None


def test_date_shift_offset_deterministic_and_bounded() -> None:
    p = Pseudonymizer(bytes.fromhex("ef" * 32))
    for i in range(50):
        off = p.date_shift_offset_days(f"patient-{i}")
        assert -182 <= off <= 182
        assert off == p.date_shift_offset_days(f"PATIENT-{i}")


def test_assert_no_collisions_raises() -> None:
    assert_no_collisions("patients", {"a": "PAT_1", "b": "PAT_2"})
    with pytest.raises(PrivacyError, match="PSEUDONYM_COLLISION"):
        assert_no_collisions("patients", {"a": "PAT_SAME", "b": "PAT_SAME"})


def test_load_or_create_hmac_key_file_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CDP_HMAC_SECRET", raising=False)
    key_file = tmp_path / ".secrets" / "hmac_key"
    k1, src1 = load_or_create_hmac_key(key_file)
    k2, src2 = load_or_create_hmac_key(key_file)
    assert len(k1) == 32
    assert k1 == k2
    assert "generated" in src1
    assert "existing" in src2


def test_load_or_create_hmac_key_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    expected = bytes.fromhex("12" * 32)
    monkeypatch.setenv("CDP_HMAC_SECRET", expected.hex())
    k, src = load_or_create_hmac_key(tmp_path / "unused_key")
    assert k == expected
    assert src == "env:CDP_HMAC_SECRET"


def test_exact_age_years_and_leap_day() -> None:
    # Day before 18th birthday -> 17
    assert exact_age_years(date(2002, 5, 10), date(2020, 5, 9)) == 17
    # Exact 18th birthday -> 18
    assert exact_age_years(date(2002, 5, 10), date(2020, 5, 10)) == 18
    # Leap-day birth: Feb 28 in non-leap year is before (2, 29)
    assert exact_age_years(date(2000, 2, 29), date(2018, 2, 28)) == 17
    assert exact_age_years(date(2000, 2, 29), date(2018, 3, 1)) == 18


def test_banding_and_race_grouping() -> None:
    assert age_band(0) == "0-17"
    assert age_band(17) == "0-17"
    assert age_band(18) == "18-29"
    assert age_band(85) == "80+"
    assert group_race("native") == "other_or_native"
    assert group_race("OTHER") == "other_or_native"
    assert group_race("white") == "white"
    assert group_race(None) == "unknown"
    assert expense_band(500.0) == "<10k"
    assert expense_band(1_500_000.0) == "1m+"
    assert coverage_band(0.0) == "0"
    assert coverage_band(12_000.0) == "5k-25k"
