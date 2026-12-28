"""Serverless-safe private database bootstrapper (stdlib-only).

For Vercel Hobby deployment, clinical_research.duckdb is NOT committed to the
public GitHub repository. Instead, the backend downloads it on cold start from
a private HTTPS source (e.g. a private GitHub Release asset API URL) into /tmp.

Security properties:
- Local development unchanged: if the local DB file exists, zero network calls occur.
- Strictly stdlib-only (urllib.request, hashlib, threading, os.replace) — zero bundle bloat.
- Strips Authorization header on cross-origin redirects (required for GitHub Release
  signed S3/Azure redirects and prevents token forwarding).
- Verifies exact byte size AND SHA-256 digest before atomic os.replace() swap.
- Thread-safe cold-start guard via module-level threading.Lock + unique temp filename.
- Never prints, logs, or includes the download URL or auth token in exceptions.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from src.logging_setup import get_logger

_BOOTSTRAP_LOCK = threading.Lock()
_CHUNK_BYTES = 1024 * 1024  # 1 MiB streaming chunks
_DOWNLOAD_TIMEOUT_SECONDS = 60
_DEFAULT_CACHE_PATH = Path(tempfile.gettempdir()) / "clinical_research.duckdb"


class _StripAuthOnCrossHostRedirect(urllib.request.HTTPRedirectHandler):
    """Prevent forwarding Authorization header to third-party signed redirect hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is None:
            return None
        old_host = urllib.parse.urlsplit(req.full_url).netloc.lower()
        new_host = urllib.parse.urlsplit(newurl).netloc.lower()
        if old_host != new_host:
            new_req.remove_header("Authorization")
            new_req.remove_header("Accept")
        return new_req


def _verify_file(path: Path, expected_bytes: int | None, expected_sha256: str | None) -> bool:
    """Verify file exists, matches optional byte size, and matches optional SHA-256."""
    if not path.is_file():
        return False
    size = path.stat().st_size
    if size == 0:
        return False
    if expected_bytes is not None and size != expected_bytes:
        return False
    if expected_sha256:
        h = hashlib.sha256()
        with path.open("rb") as f:
            while chunk := f.read(_CHUNK_BYTES):
                h.update(chunk)
        if h.hexdigest().lower() != expected_sha256.lower():
            return False
    return True


def _parse_expected_bytes(raw: str | None) -> int | None:
    if not raw or not raw.strip():
        return None
    val = int(raw.strip())
    if val <= 0:
        raise ValueError("RESEARCH_DB_EXPECTED_BYTES must be positive.")
    return val


def ensure_research_db_available(
    local_path: Path,
    *,
    cache_path: Path | None = None,
) -> Path:
    """Return a verified readable path to clinical_research.duckdb.

    Order:
      1. If `local_path` exists locally -> return immediately (zero network calls).
      2. If cached `cache_path` (default /tmp/clinical_research.duckdb) passes size+SHA-256 -> return.
      3. Otherwise download from `RESEARCH_DB_URL` using optional Bearer token
         `RESEARCH_DB_AUTH_TOKEN`, verify exact byte size + SHA-256, and atomically swap.
    """
    if local_path.is_file():
        return local_path

    logger = get_logger("cdp.api.bootstrap")
    target = Path(cache_path) if cache_path is not None else _DEFAULT_CACHE_PATH
    expected_bytes = _parse_expected_bytes(os.environ.get("RESEARCH_DB_EXPECTED_BYTES"))
    expected_sha256 = (os.environ.get("RESEARCH_DB_EXPECTED_SHA256") or "").strip().lower() or None

    # Fast path without acquiring lock when cache is already verified
    if target.is_file() and _verify_file(target, expected_bytes, expected_sha256):
        return target

    url = (os.environ.get("RESEARCH_DB_URL") or "").strip()
    if not url:
        raise FileNotFoundError("Research database is not available.")

    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https":
        raise RuntimeError("Database download source must use HTTPS.")

    token = (os.environ.get("RESEARCH_DB_AUTH_TOKEN") or "").strip()

    with _BOOTSTRAP_LOCK:
        # Re-check inside lock so concurrent cold starts only download once
        if target.is_file() and _verify_file(target, expected_bytes, expected_sha256):
            return target

        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.parent / f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp"

        headers: dict[str, str] = {
            "User-Agent": "meridian-clinical-research-api/1.0",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if "api.github.com" in parsed.netloc.lower():
            headers["Accept"] = "application/octet-stream"
            headers["X-GitHub-Api-Version"] = "2022-11-28"

        req = urllib.request.Request(url, headers=headers, method="GET")
        opener = urllib.request.build_opener(_StripAuthOnCrossHostRedirect())

        downloaded = 0
        digest = hashlib.sha256()
        try:
            with opener.open(req, timeout=_DOWNLOAD_TIMEOUT_SECONDS) as resp:
                with tmp_path.open("wb") as out:
                    while chunk := resp.read(_CHUNK_BYTES):
                        out.write(chunk)
                        downloaded += len(chunk)
                        digest.update(chunk)
        except urllib.error.HTTPError as exc:
            _cleanup(tmp_path)
            logger.error("research_db_download_http_error", extra={"status_code": exc.code})
            raise RuntimeError(f"Database bootstrap download failed (HTTP {exc.code}).") from None
        except Exception as exc:
            _cleanup(tmp_path)
            logger.error("research_db_download_error", extra={"error_type": type(exc).__name__})
            raise RuntimeError("Database bootstrap download failed.") from None

        if downloaded == 0:
            _cleanup(tmp_path)
            raise RuntimeError("Downloaded database file is empty.")
        if expected_bytes is not None and downloaded != expected_bytes:
            _cleanup(tmp_path)
            logger.error(
                "research_db_size_mismatch",
                extra={"actual_bytes": downloaded, "expected_bytes": expected_bytes},
            )
            raise RuntimeError("Downloaded database file size verification failed.")
        actual_sha = digest.hexdigest().lower()
        if expected_sha256 and actual_sha != expected_sha256:
            _cleanup(tmp_path)
            logger.error("research_db_checksum_mismatch")
            raise RuntimeError("Downloaded database checksum verification failed.")

        os.replace(tmp_path, target)
        logger.info("research_db_bootstrap_ready", extra={"bytes": downloaded})
        return target


def _cleanup(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass
