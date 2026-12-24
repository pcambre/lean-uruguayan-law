#!/usr/bin/env python3
"""Anti-cheat gate for the UyLaw Lean sources.

Three checks, all of which must pass in CI:

1. Source scan (always): every .lean file under UyLaw/ plus UyLaw.lean is
   scanned, with comments and string/char literals stripped, for constructs that
   would weaken the trust base: sorry, admit, native_decide, axiom, axioms,
   partial, unsafe, opaque, extern, implemented_by, any `debug.*` option
   (such as `debug.skipKernelTC`), and any import outside core Lean / UyLaw
   (e.g. Mathlib).

2. Proof-shape gate (always): every theorem in generated check shards
   (`UyLaw/C/*.lean`) and `UyLaw/Examples.lean` must be public (not `private`,
   so `#print axioms` can inspect it) and proved `by decide +kernel`.

3. Axiom audit (--axioms, needs a built project): every declared theorem is
   audited per module with `#print axioms` (one module at a time so auditing
   scales cleanly to sharded corpora without loading every shard into memory).
   Only `propext`, `Quot.sound`, and `Classical.choice` are allowed;
   `Lean.ofReduceBool`, `Lean.trustCompiler`, and `sorryAx` fail the gate.

Usage: python3 -I tools/check_lean_source.py [--axioms] [ROOT]
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BANNED = [
    "sorry",
    "admit",
    "native_decide",
    "axiom",
    "axioms",
    "partial",
    "unsafe",
    "opaque",
    "extern",
    "implemented_by",
    "skipKernelTC",
]
BANNED_RE = re.compile(r"(?<![\w.'])(" + "|".join(map(re.escape, BANNED)) + r")(?![\w'])")
DEBUG_OPT_RE = re.compile(r"\bset_option\s+debug\.\w+")
IMPORT_RE = re.compile(r"^\s*import\s+(.+)$", re.MULTILINE)
ALLOWED_IMPORT_ROOTS = ("UyLaw", "Init", "Std", "Lean")
THEOREM_RE = re.compile(
    r"^\s*(?:@\[[^\]]*\]\s*)?((?:(?:private|protected|noncomputable)\s+)*)(?:theorem|lemma)\s+([^\s:({\[]+)",
    re.MULTILINE,
)
BLOCK_RE = re.compile(r"^\s*(namespace|section|end)(?:\s+([\w.]+))?\s*$", re.MULTILINE)
DECIDE_KERNEL_RE = re.compile(r":=\s*by\s+decide\s+\+kernel\s*$")
ALLOWED_AXIOMS = {"propext", "Quot.sound", "Classical.choice"}


def strip_comments_and_strings(src: str) -> str:
    """Replace comments and string/char literals with spaces, keeping newlines
    so that reported line numbers stay accurate."""
    out: list[str] = []
    i, n, depth = 0, len(src), 0
    while i < n:
        c = src[i]
        two = src[i : i + 2]
        if depth > 0:
            if two == "/-":
                depth += 1
                out.append("  ")
                i += 2
            elif two == "-/":
                depth -= 1
                out.append("  ")
                i += 2
            else:
                out.append("\n" if c == "\n" else " ")
                i += 1
        elif two == "/-":
            depth = 1
            out.append("  ")
            i += 2
        elif two == "--":
            j = src.find("\n", i)
            j = n if j == -1 else j
            out.append(" " * (j - i))
            i = j
        elif c == '"':
            j = i + 1
            while j < n and src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            j = min(j + 1, n)
            out.append("".join("\n" if ch == "\n" else " " for ch in src[i:j]))
            i = j
        elif c == "'" and i + 2 < n and (
            src[i + 2] == "'" or (src[i + 1] == "\\" and i + 3 < n and src[i + 3] == "'")
        ):
            # Char literal 'x' or '\n'; leave primes in identifiers (x') alone.
            if i > 0 and (src[i - 1].isalnum() or src[i - 1] in "_'"):
                out.append(c)
                i += 1
                continue
            j = src.find("'", i + 1) + 1
            out.append(" " * (j - i))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def lean_files(root: Path) -> list[Path]:
    files = sorted((root / "UyLaw").rglob("*.lean"))
    top = root / "UyLaw.lean"
    return ([top] if top.exists() else []) + files


def module_name_for(root: Path, path: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    return ".".join(rel.parts)


def requires_decide_kernel(rel: Path) -> bool:
    parts = rel.parts
    return (
        (len(parts) >= 3 and parts[0] == "UyLaw" and parts[1] == "C")
        or parts == ("UyLaw", "Examples.lean")
        or parts == ("UyLaw", "Rules", "ConstSubdivisions.lean")
        or parts == ("UyLaw", "Rules", "CorpusSubdivisions.lean")
    )


def extract_theorems(clean: str) -> list[tuple[int, str, str, int]]:
    """Return `(line, modifiers, qualified_name, start_offset)` for each theorem."""
    events: list[tuple[int, str, str, str]] = []
    for m in BLOCK_RE.finditer(clean):
        events.append((m.start(), "blk", m.group(1), m.group(2) or ""))
    for m in THEOREM_RE.finditer(clean):
        events.append((m.start(), "thm", m.group(1), m.group(2)))

    # Track namespace/section frames so `end` closing a `section` does not pop a namespace.
    frames: list[tuple[str, list[str]]] = []
    out: list[tuple[int, str, str, int]] = []
    for pos, kind, word, name in sorted(events):
        if kind == "blk":
            if word == "namespace":
                frames.append(("namespace", name.split(".")))
            elif word == "section":
                frames.append(("section", name.split(".") if name else []))
            elif word == "end":
                if not frames:
                    continue
                if not name:
                    frames.pop()
                else:
                    parts = name.split(".")
                    if frames[-1][1] == parts:
                        frames.pop()
                    elif frames[-1][0] == "namespace" and frames[-1][1][-len(parts) :] == parts:
                        frames[-1] = ("namespace", frames[-1][1][: -len(parts)])
                        if not frames[-1][1]:
                            frames.pop()
        else:
            ns_parts = [p for fkind, fparts in frames if fkind == "namespace" for p in fparts]
            qname = ".".join(ns_parts + [name])
            line = clean.count("\n", 0, pos) + 1
            out.append((line, word, qname, pos))
    return out


def check_decide_kernel_proofs(
    rel: Path, clean: str, thms: list[tuple[int, str, str, int]]
) -> list[str]:
    """Verify every theorem in a check module is public and proved `by decide +kernel`."""
    errors: list[str] = []
    # Find boundaries of top-level declarations/blocks to slice each theorem body.
    decl_starts = sorted(
        {m.start() for m in THEOREM_RE.finditer(clean)}
        | {m.start() for m in BLOCK_RE.finditer(clean)}
        | {
            m.start()
            for m in re.finditer(
                r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*(?:def|abbrev|structure|inductive|class|instance|open|set_option)\b",
                clean,
                re.MULTILINE,
            )
        }
    )
    for line, mods, qname, start in thms:
        if "private" in mods.split():
            errors.append(f"{rel}:{line}: theorem `{qname}` must not be `private` (hides from axiom audit)")
        nxt = next((p for p in decl_starts if p > start), len(clean))
        body = clean[start:nxt].rstrip()
        if not DECIDE_KERNEL_RE.search(body):
            errors.append(f"{rel}:{line}: theorem `{qname}` must be proved `:= by decide +kernel`")
    return errors


def scan(root: Path) -> tuple[list[str], dict[str, list[str]]]:
    errors: list[str] = []
    theorems_by_module: dict[str, list[str]] = {}
    for path in lean_files(root):
        rel = path.relative_to(root)
        clean = strip_comments_and_strings(path.read_text(encoding="utf-8"))
        for m in BANNED_RE.finditer(clean):
            line = clean.count("\n", 0, m.start()) + 1
            errors.append(f"{rel}:{line}: banned construct `{m.group(1)}`")
        for m in DEBUG_OPT_RE.finditer(clean):
            line = clean.count("\n", 0, m.start()) + 1
            errors.append(f"{rel}:{line}: banned debug option `{m.group(0)}`")
        for m in IMPORT_RE.finditer(clean):
            for mod in m.group(1).split():
                if mod.split(".")[0] not in ALLOWED_IMPORT_ROOTS:
                    line = clean.count("\n", 0, m.start()) + 1
                    errors.append(f"{rel}:{line}: import outside core Lean / UyLaw: `{mod}`")
        thms = extract_theorems(clean)
        if requires_decide_kernel(rel):
            errors.extend(check_decide_kernel_proofs(rel, clean, thms))
        if thms:
            mod = module_name_for(root, path)
            theorems_by_module[mod] = [qname for _, _, qname, _ in thms]
    return errors, theorems_by_module


def find_lake() -> str | None:
    found = shutil.which("lake")
    if found:
        return found
    elan_lake = Path.home() / ".elan" / "bin" / "lake"
    return str(elan_lake) if elan_lake.is_file() else None


def audit_axioms(root: Path, theorems_by_module: dict[str, list[str]]) -> list[str]:
    """Audit axioms one module at a time so sharded builds stay memory-bounded."""
    lake = find_lake()
    if lake is None:
        return [
            "axiom audit: `lake` not found in PATH or ~/.elan/bin "
            "(install elan: curl https://elan.lean-lang.org/elan-init.sh -sSf | sh)"
        ]
    errors: list[str] = []
    for mod, thms in sorted(theorems_by_module.items()):
        if not thms:
            continue
        with tempfile.NamedTemporaryFile("w", suffix=".lean", delete=False, encoding="utf-8") as f:
            f.write(f"import {mod}\n")
            for t in thms:
                f.write(f"#print axioms {t}\n")
            tmp = f.name
        try:
            proc = subprocess.run(
                [lake, "env", "lean", tmp],
                cwd=root,
                capture_output=True,
                text=True,
            )
        finally:
            Path(tmp).unlink(missing_ok=True)
        out = proc.stdout + proc.stderr
        if proc.returncode != 0:
            errors.append(f"axiom audit ({mod}): lean failed:\n{out}")
            continue
        seen = 0
        for m in re.finditer(
            r"'([^']+)' (does not depend on any axioms|depends on axioms: \[([^\]]*)\])", out
        ):
            seen += 1
            used = {a.strip() for a in (m.group(3) or "").split(",") if a.strip()}
            bad = used - ALLOWED_AXIOMS
            if bad:
                errors.append(f"axiom audit ({mod}): {m.group(1)} depends on {sorted(bad)}")
        if seen != len(thms):
            errors.append(
                f"axiom audit ({mod}): expected {len(thms)} results, parsed {seen}:\n{out}"
            )
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "root", nargs="?", default=Path(__file__).resolve().parent.parent, type=Path
    )
    ap.add_argument(
        "--axioms",
        action="store_true",
        help="also run per-module `#print axioms` on every theorem (needs lake build)",
    )
    args = ap.parse_args()

    errors, theorems_by_module = scan(args.root)
    total_theorems = sum(len(v) for v in theorems_by_module.values())
    if args.axioms and not errors:
        errors += audit_axioms(args.root, theorems_by_module)

    for e in errors:
        print(e, file=sys.stderr)
    files = len(lean_files(args.root))
    status = "FAIL" if errors else "OK"
    audit = (
        f", axioms audited for {total_theorems} theorems across {len(theorems_by_module)} module(s)"
        if args.axioms
        else f", {total_theorems} theorems checked"
    )
    print(f"check_lean_source: {status}: {files} files scanned{audit}, {len(errors)} problems")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
