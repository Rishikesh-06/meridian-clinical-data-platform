"""Unit tests for serverless-safe private database bootstrapping."""

from __future__ import annotations

import concurrent.futures
import hashlib
import io
from pathlib import Path
from unittest.mock import patch

import pytest

from src.api.db_bootstrap import ensure_research_db_available


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._buf = io.BytesIO(payload)

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _FakeOpener:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.calls = 0

    def open(self, req, timeout: int = 60) -> _FakeResponse:  # type: ignore[no-untyped-def]
        self.calls += 1
        return _FakeResponse(self.payload)


def test_local_db_preferred_without_network(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    local_db = tmp_path / "clinical_research.duckdb"
    local_db.write_bytes(b"local-duckdb-bytes")
    monkeypatch.setenv("RESEARCH_DB_URL", "https://api.github.com/repos/x/y/releases/assets/1")

    with patch("src.api.db_bootstrap.urllib.request.build_opener") as mock_opener:
        resolved = ensure_research_db_available(local_db, cache_path=tmp_path / "cache.duckdb")
        assert resolved == local_db
        mock_opener.assert_not_called()


def test_cold_start_download_verifies_and_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"verified-duckdb-payload-12345"
    sha = hashlib.sha256(payload).hexdigest()
    missing_local = tmp_path / "missing.duckdb"
    cache_path = tmp_path / "tmp_cache" / "clinical_research.duckdb"
    fake_opener = _FakeOpener(payload)

    monkeypatch.setenv("RESEARCH_DB_URL", "https://api.github.com/repos/owner/priv/releases/assets/99")
    monkeypatch.setenv("RESEARCH_DB_AUTH_TOKEN", "ghp_secret_test_token")
    monkeypatch.setenv("RESEARCH_DB_EXPECTED_BYTES", str(len(payload)))
    monkeypatch.setenv("RESEARCH_DB_EXPECTED_SHA256", sha)

    with patch("src.api.db_bootstrap.urllib.request.build_opener", return_value=fake_opener):
        p1 = ensure_research_db_available(missing_local, cache_path=cache_path)
        assert p1 == cache_path
        assert cache_path.read_bytes() == payload
        assert fake_opener.calls == 1

        # Second call hits verified cache without re-downloading
        p2 = ensure_research_db_available(missing_local, cache_path=cache_path)
        assert p2 == cache_path
        assert fake_opener.calls == 1


def test_checksum_mismatch_rejects_and_never_leaks_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"corrupted-payload"
    missing_local = tmp_path / "missing.duckdb"
    cache_path = tmp_path / "tmp_cache" / "clinical_research.duckdb"
    secret_url = "https://api.github.com/repos/owner/secret-repo/releases/assets/42"
    secret_tok = "ghp_SUPER_SECRET_NEVER_LEAK"

    monkeypatch.setenv("RESEARCH_DB_URL", secret_url)
    monkeypatch.setenv("RESEARCH_DB_AUTH_TOKEN", secret_tok)
    monkeypatch.setenv("RESEARCH_DB_EXPECTED_BYTES", str(len(payload)))
    monkeypatch.setenv("RESEARCH_DB_EXPECTED_SHA256", "0" * 64)

    with patch(
        "src.api.db_bootstrap.urllib.request.build_opener",
        return_value=_FakeOpener(payload),
    ):
        with pytest.raises(RuntimeError, match="checksum verification failed") as exc_info:
            ensure_research_db_available(missing_local, cache_path=cache_path)
        msg = str(exc_info.value)
        assert secret_url not in msg
        assert secret_tok not in msg
        assert not cache_path.exists()


def test_concurrent_cold_starts_download_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"concurrent-safe-payload"
    sha = hashlib.sha256(payload).hexdigest()
    missing_local = tmp_path / "missing.duckdb"
    cache_path = tmp_path / "tmp_cache" / "clinical_research.duckdb"
    fake_opener = _FakeOpener(payload)

    monkeypatch.setenv("RESEARCH_DB_URL", "https://api.github.com/repos/owner/priv/releases/assets/7")
    monkeypatch.setenv("RESEARCH_DB_EXPECTED_BYTES", str(len(payload)))
    monkeypatch.setenv("RESEARCH_DB_EXPECTED_SHA256", sha)

    with patch("src.api.db_bootstrap.urllib.request.build_opener", return_value=fake_opener):
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            paths = list(
                ex.map(
                    lambda _: ensure_research_db_available(missing_local, cache_path=cache_path),
                    range(6),
                )
            )
    assert all(p == cache_path for p in paths)
    assert fake_opener.calls == 1
