#!/usr/bin/env python3
"""Polite, cached IMPO JSON fetcher for UyLaw.

Implements MODEL.md M-01 (raw bytes stored unchanged, gzipped, with SHA-256)
and respects IMPO's robots.txt Crawl-Delay (10 s by default) between live
network requests. Cached files are never re-fetched unless `--force` is passed.

Usage:
  python3 -I tools/fetch.py --pilot
  python3 -I tools/fetch.py --phase2
  python3 -I tools/fetch.py --catalog catalog/norms.json --only-missing --skip-errors
  python3 -I tools/fetch.py --catalog catalog/norms.json --limit 25 --priority ver
  python3 -I tools/fetch.py constitucion/1967-1967 codigo-civil/16603-1994
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from impo_common import IMPO_BASE_URL, PHASE2_NORMS, PHASE4_DECREES, PILOT_NORMS

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = ROOT / ".cache" / "impo"
USER_AGENT = "lean-uruguayan-law/0.1 (+https://github.com/pcambre/lean-uruguayan-law; open-data research)"


def cache_path_for(cache_dir: Path, norm_id: str) -> Path:
    return cache_dir / f"{norm_id}.json.gz"


def load_manifest(cache_dir: Path) -> dict:
    mp = cache_dir / "manifest.json"
    if mp.exists():
        doc = json.loads(mp.read_text(encoding="utf-8"))
        doc.setdefault("entries", {})
        doc.setdefault("errors", {})
        return doc
    return {"schema_version": 1, "entries": {}, "errors": {}}


def save_manifest(cache_dir: Path, manifest: dict) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    mp = cache_dir / "manifest.json"
    mp.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _http_get(url: str, timeout: int) -> tuple[int, str, bytes]:
    """Perform an HTTPS GET with full TLS verification.

    Uses Python's urllib first; if Python's local OpenSSL lacks the OS root CA
    bundle (common with python.org macOS installers), falls back to the system
    `curl` binary which validates TLS against the OS trust store.
    """
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()
    except urllib.error.URLError as exc:
        if not isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise
        curl = shutil.which("curl")
        if not curl:
            raise
        proc = subprocess.run(
            [
                curl,
                "-fsSL",
                "--max-time",
                str(timeout),
                "-A",
                USER_AGENT,
                "-D",
                "-",
                url,
            ],
            capture_output=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"curl failed ({proc.returncode}): {proc.stderr.decode('utf-8', errors='replace').strip()}")
        # Split final HTTP response headers from body (handle redirects with multiple header blocks)
        raw_out = proc.stdout
        sep = b"\r\n\r\n"
        status, content_type = 200, ""
        while raw_out.startswith(b"HTTP/") and sep in raw_out:
            hdr_blob, raw_out = raw_out.split(sep, 1)
            hdr_lines = hdr_blob.decode("latin-1").splitlines()
            if hdr_lines:
                parts = hdr_lines[0].split()
                if len(parts) >= 2 and parts[1].isdigit():
                    status = int(parts[1])
            for hl in hdr_lines[1:]:
                if hl.lower().startswith("content-type:"):
                    content_type = hl.split(":", 1)[1].strip()
        return status, content_type, raw_out


def fetch_one(
    norm_id: str,
    cache_dir: Path,
    manifest: dict,
    *,
    force: bool = False,
    timeout: int = 240,
) -> tuple[bool, dict]:
    """Fetch a single norm if not cached. Returns `(did_network_request, entry)`."""
    dest = cache_path_for(cache_dir, norm_id)
    if dest.exists() and not force and norm_id in manifest["entries"]:
        return False, manifest["entries"][norm_id]

    url = f"{IMPO_BASE_URL}/{norm_id}?json=true"
    last_exc: Exception | None = None
    for attempt in range(1, 4):
        try:
            status, content_type, raw = _http_get(url, timeout=timeout)
            if status in (502, 503, 504) and attempt < 3:
                time.sleep(15 * attempt)
                continue
            if status >= 400:
                raise RuntimeError(f"HTTP {status} for {url}")
            break
        except Exception as exc:
            last_exc = exc
            if attempt < 3:
                time.sleep(15 * attempt)
            else:
                raise last_exc

    # Validate IMPO returned JSON (not an HTML 404/maintenance page with HTTP 200)
    try:
        parsed_check = json.loads(raw.decode("latin-1"), strict=False)
        if not isinstance(parsed_check, dict) or "articulos" not in parsed_check:
            raise RuntimeError(f"Non-norm JSON payload for {url} (keys={list(parsed_check)[:5] if isinstance(parsed_check, dict) else type(parsed_check).__name__})")
    except json.JSONDecodeError as exc:
        preview = raw[:120].decode("latin-1", errors="replace").replace("\n", " ")
        raise RuntimeError(f"Invalid JSON payload for {url}: {exc} (preview={preview!r})") from exc

    dest.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(dest, "wb", compresslevel=6) as gz:
        gz.write(raw)

    sha256 = hashlib.sha256(raw).hexdigest()
    entry = {
        "norm_id": norm_id,
        "url": url,
        "http_status": status,
        "content_type": content_type,
        "raw_bytes": len(raw),
        "sha256": sha256,
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cache_file": str(dest.relative_to(cache_dir)),
    }
    manifest["entries"][norm_id] = entry
    manifest.get("errors", {}).pop(norm_id, None)
    return True, entry


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("norm_ids", nargs="*", help="Canonical IMPO NormIds (e.g. constitucion/1967-1967)")
    ap.add_argument("--pilot", action="store_true", help="Fetch Phase 1 pilot norms (Constitution + Disposiciones Transitorias)")
    ap.add_argument("--phase2", action="store_true", help="Fetch Phase 2 norms (Constitution + 13 Codes + TOCAF + 3 flagship laws)")
    ap.add_argument("--phase4-decrees", action="store_true", help="Fetch Phase 4 landmark regulatory decrees (6 decrees)")
    ap.add_argument("--catalog", type=Path, default=None, help="Read target NormIds from catalog/norms.json")
    ap.add_argument("--priority", choices=["all", "ver"], default="all", help="With --catalog: all norms or only ver_refs>0 + seeds")
    ap.add_argument("--limit", type=int, default=0, help="Maximum number of live downloads in this run (0 = unlimited)")
    ap.add_argument("--only-missing", action="store_true", help="Skip norms already cached in --cache-dir")
    ap.add_argument("--skip-errors", action="store_true", help="Log HTTP/JSON failures to manifest['errors'] and continue batch")
    ap.add_argument("--retry-errors", action="store_true", help="Retry norms previously recorded in manifest['errors']")
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    ap.add_argument("--delay", type=float, default=10.0, help="Seconds between live requests (default: 10, per robots.txt)")
    ap.add_argument("--force", action="store_true", help="Re-fetch even if already cached")
    ap.add_argument("--timeout", type=int, default=300, help="HTTP timeout in seconds (large Codes need >180s)")
    args = ap.parse_args()

    targets: list[str] = []
    if args.pilot:
        targets.extend(PILOT_NORMS)
    if args.phase2:
        targets.extend(PHASE2_NORMS)
    if args.phase4_decrees:
        targets.extend(PHASE4_DECREES)
    if args.catalog:
        cat = json.loads(args.catalog.read_text(encoding="utf-8"))
        for item in cat.get("entries", []):
            if args.priority == "ver" and "phase2_seed" not in item.get("origins", []) and item.get("ver_refs", 0) == 0:
                continue
            targets.append(item["norm_id"])
    targets.extend(args.norm_ids)
    # Preserve order, deduplicate
    targets = list(dict.fromkeys(targets))
    if not targets:
        ap.error("Provide --pilot, --phase2, --catalog, and/or at least one norm_id")

    manifest = load_manifest(args.cache_dir)
    fetched_count = 0
    error_count = 0
    skipped_cached = 0
    for idx, norm_id in enumerate(targets):
        if args.limit > 0 and fetched_count >= args.limit:
            break
        already_cached = cache_path_for(args.cache_dir, norm_id).exists() and norm_id in manifest["entries"]
        if args.only_missing and already_cached and not args.force:
            skipped_cached += 1
            continue
        if (
            not args.force
            and not args.retry_errors
            and norm_id in manifest.get("errors", {})
        ):
            continue
        try:
            did_net, entry = fetch_one(
                norm_id,
                args.cache_dir,
                manifest,
                force=args.force,
                timeout=args.timeout,
            )
            save_manifest(args.cache_dir, manifest)
            tag = "FETCHED" if did_net else "CACHED "
            print(
                f"[{tag}] ({idx + 1}/{len(targets)}) {norm_id} "
                f"({entry['raw_bytes']:,} bytes, sha256={entry['sha256'][:12]})",
                flush=True,
            )
            if did_net:
                fetched_count += 1
                if args.limit > 0 and fetched_count >= args.limit:
                    break
                remaining = targets[idx + 1 :]
                need_more = any(
                    args.force or not cache_path_for(args.cache_dir, r).exists() or r not in manifest["entries"]
                    for r in remaining
                )
                if need_more and args.delay > 0:
                    time.sleep(args.delay)
        except Exception as exc:
            error_count += 1
            err_msg = f"HTTP {exc.code} {exc.reason}" if isinstance(exc, urllib.error.HTTPError) else str(exc)
            print(f"[ERROR] ({idx + 1}/{len(targets)}) {norm_id}: {err_msg}", file=sys.stderr, flush=True)
            manifest.setdefault("errors", {})[norm_id] = {
                "norm_id": norm_id,
                "error": err_msg,
                "failed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            save_manifest(args.cache_dir, manifest)
            if not args.skip_errors:
                return 1
            if args.delay > 0 and idx + 1 < len(targets):
                time.sleep(args.delay)

    print(
        f"fetch: OK (targets={len(targets)}, downloaded={fetched_count}, "
        f"cached_skipped={skipped_cached}, errors={error_count})",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
