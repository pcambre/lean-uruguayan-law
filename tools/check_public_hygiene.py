#!/usr/bin/env python3
"""Public-repository security, privacy, and boundary hygiene checker for UyLaw.

Fails with exit code 1 if any of the following are detected:
  1. Missing required governance files (LICENSE, SECURITY.md, .gitignore).
  2. Private product paths leaking into the public Lean/open-data repository
     (web/, api/, extension/, infra/, docs/UI_PLAN.md, docs/assets/).
  3. Secret/credential files (.env*, *.pem, *.key, private SSH keys, etc.).
  4. High-confidence secret/token patterns, embedded URL credentials, or
     local machine home paths (/Users/..., /home/..., C:\\Users\\...) in text files.
  5. Tracked OS clutter (.DS_Store) or unexpected non-IMPO files in golden/fixtures/.

Usage:
  python3 -I tools/check_public_hygiene.py
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {".git", ".lake", ".cache", "__pycache__", ".venv", "src-data"}
REQUIRED_FILES = ("LICENSE", "SECURITY.md", ".gitignore")

FORBIDDEN_PATH_PREFIXES = (
    "web/",
    "api/",
    "extension/",
    "infra/",
    "docs/assets/",
)
FORBIDDEN_EXACT_PATHS = {
    "docs/UI_PLAN.md",
}

FORBIDDEN_FILENAMES = {
    ".env",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "credentials.json",
}
FORBIDDEN_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks")

ALLOWED_FIXTURE_DIRS = {
    "constitucion",
    "disposiciones-transitorias-especiales-constitucion",
    "codigos",
    "tocaf2012",
    "leyes",
    "decretos-ley",
    "decretos",
}

TEXT_SKIP_SUFFIXES = {".gz", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".ico", ".zip", ".zst"}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("GitHub classic PAT", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("GitHub fine-grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("OpenAI/Stripe-style secret key", re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{20,}\b")),
    ("AWS access key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("PEM private key block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("URL with embedded credentials", re.compile(r"https?://[^/\s:@\"']+?:[^/\s:@\"']+?@[A-Za-z0-9.-]+")),
]

LOCAL_PATH_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("macOS home path", re.compile(r"/Users/[A-Za-z0-9._-]+/")),
    ("Linux home path", re.compile(r"/home/[A-Za-z0-9._-]+/")),
    ("Windows home path", re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+\\")),
]


def iter_repo_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        rel_parts = path.relative_to(root).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        if path.is_file():
            files.append(path)
    return files


def git_tracked_files(root: Path) -> list[str]:
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def check_governance(root: Path) -> list[str]:
    errors: list[str] = []
    for rel in REQUIRED_FILES:
        if not (root / rel).is_file():
            errors.append(f"missing required governance file: {rel}")
    return errors


def check_paths(root: Path, files: list[Path]) -> list[str]:
    errors: list[str] = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        name = path.name
        if rel in FORBIDDEN_EXACT_PATHS or any(rel.startswith(p) for p in FORBIDDEN_PATH_PREFIXES):
            errors.append(f"forbidden private-product path in public repo: {rel}")
        if name in FORBIDDEN_FILENAMES or name.startswith(".env.") or name.endswith(FORBIDDEN_SUFFIXES):
            errors.append(f"forbidden secret/credential filename: {rel}")
        if rel.startswith("golden/fixtures/") and rel != "golden/fixtures/manifest.json":
            sub = rel[len("golden/fixtures/") :]
            top = sub.split("/", 1)[0]
            if not (
                top in ALLOWED_FIXTURE_DIRS
                or top.startswith("codigo-")
            ):
                errors.append(f"unexpected directory in golden/fixtures/: {rel}")
            if not rel.endswith(".json.gz"):
                errors.append(f"unexpected non-.json.gz file in golden/fixtures/: {rel}")
    return errors


def check_tracked(root: Path) -> list[str]:
    errors: list[str] = []
    for rel in git_tracked_files(root):
        if Path(rel).name == ".DS_Store":
            errors.append(f"tracked macOS clutter file: {rel}")
        if rel in FORBIDDEN_EXACT_PATHS or any(rel.startswith(p) for p in FORBIDDEN_PATH_PREFIXES):
            errors.append(f"tracked private-product file: {rel}")
    return errors


def check_contents(root: Path, files: list[Path]) -> list[str]:
    errors: list[str] = []
    self_rel = Path(__file__).resolve().relative_to(root).as_posix()
    for path in files:
        rel = path.relative_to(root).as_posix()
        if rel == self_rel:
            continue
        if path.suffix.lower() in TEXT_SKIP_SUFFIXES:
            continue
        try:
            raw = path.read_bytes()
        except OSError as exc:
            errors.append(f"cannot read {rel}: {exc}")
            continue
        if b"\x00" in raw[:4096]:
            continue
        text = raw.decode("utf-8", errors="replace")
        for label, pat in SECRET_PATTERNS:
            for m in pat.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                errors.append(f"{rel}:{line_no}: matched {label}")
        for label, pat in LOCAL_PATH_PATTERNS:
            for m in pat.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                errors.append(f"{rel}:{line_no}: matched {label} ({m.group(0)!r})")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Check UyLaw public repo hygiene.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root path")
    args = parser.parse_args()
    root = args.root.resolve()

    files = iter_repo_files(root)
    errors: list[str] = []
    errors.extend(check_governance(root))
    errors.extend(check_paths(root, files))
    errors.extend(check_tracked(root))
    errors.extend(check_contents(root, files))

    if errors:
        print(f"check_public_hygiene: FAILED ({len(errors)} issue(s)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"check_public_hygiene: OK ({len(files)} files scanned, 0 issues)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
