#!/usr/bin/env python3
"""Phase 4 subdivision-level (`inciso`, `numeral`, `literal`) analyzer & Lean generator.

Extracts:
  1. Per-article subdivision inventories (`incisoCount`, `numerals`, `literals`)
     from IMPO `textoArticulo` using strict line-start numeral/literal parsing
     and top-level prose inciso counting.
  2. Prose subdivision citations (`inciso X del artículo N`, `numeral X del artículo N`,
     `literal X) del artículo N`) across the active corpus.
  3. Reports full corpus subdivision verification to `results/subdivision_report.json`
     and `results/subdivision_faults.csv`.
  4. Emits BOTH:
     - `UyLaw/Rules/ConstSubdivisions.lean` certifying all Constitution subdivision
       citations (faults + explicit `incisoAsNumeral` aliases) via `by decide +kernel`.
     - `UyLaw/Rules/CorpusSubdivisions.lean` certifying ALL corpus subdivision
       citations across all in-scope norms via `by decide +kernel`.

Usage:
  python3 -I tools/check_subdivisions.py --phase 4 --cache-dir golden/fixtures
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_refs import (
    AMENDING_COLLAPSED_LEAD_RE,
    EMBEDDED_REPLACEMENT_RE,
    FUENTE_CREDIT_RE,
    _clause_after,
    _clause_after_loose,
    _clause_before,
    _resolve_binding,
    _resolve_series_nr,
    citation_year_range,
)
from impo_common import (
    PHASE_IN_SCOPE_BASES,
    ROMAN_INDEX,
    emit_balanced_tree,
    fold,
    heap_codes,
    lean_str,
    load_law_index,
    resolve_phase_norms,
    strip_html,
)
from parse_impo import ParsedNode, ParsedNorm, load_cached_norm, roman_items

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = ROOT / "golden" / "fixtures"

ORDINAL_TO_NUM: dict[str, str] = {
    "primero": "1", "primera": "1", "1": "1",
    "segundo": "2", "segunda": "2", "2": "2",
    "tercero": "3", "tercera": "3", "3": "3",
    "cuarto": "4", "cuarta": "4", "4": "4",
    "quinto": "5", "quinta": "5", "5": "5",
    "sexto": "6", "sexta": "6", "6": "6",
    "septimo": "7", "septima": "7", "7": "7",
    "octavo": "8", "octava": "8", "8": "8",
    "noveno": "9", "novena": "9", "9": "9",
    "decimo": "10", "decima": "10", "10": "10",
    "undecimo": "11", "decimoprimero": "11", "11": "11",
    "decimotercero": "13", "decimotercera": "13", "13": "13",
    "duodecimo": "12", "decimosegundo": "12", "12": "12",
}

# Abbreviations that end in "." without terminating a sentence/paragraph.
ABBREV_END_RE = re.compile(
    r"(?:\b(?:Dr|Dra|Sr|Sra|Ing|Arq|Esc|Cr|Lic|Prof|Art|Arts|Cap|Inc|Nro|Num|Pág|Vol|Ed|etc|Bs|As|EE|UU|S\.A|S\.R\.L)|\b[A-Z])\.$"
)
SENT_END_RE = re.compile(r"(?:\.-?|\:\s*|\(\*\)|\"\.)\s*$")
RUBRIC_LINE_RE = re.compile(r"^\s*\([^)]{2,120}\)\.?\s*-?\s*$")

# Strict line-start numeral marker (never matches mid-line prose like "(rubro 0)" or "numeral 9º)").
# Covers IMPO conventions:
#   1.º) / 1.° Text (old laws) / 1º) / 1°) / 1o) / 1) / 1º.- / 1º- / 1°.Text / 1º  Text / 1.- / 1.o Text / 1. Text
NUM_START_RE = re.compile(
    r"^\s*(\d{1,2})(?:"
    r"\s*[º°o]\)"
    r"|-(?=[A-ZÁÉÍÓÚÑ])"
    r"|\)"
    r"|[º°]\s*\.-"
    r"|[º°]\s*-"
    r"|[º°]\.(?:\s*|\b)"
    r"|[º°]\s+"
    r"|\.-"
    r"|\.o\s+"
    r"|\.\s*[º°]\s*(?:\)|\.-|-|\s)"
    r"|\.\s+"
    r")"
)
# `A) Text`, `A.- Text`, `A. Text`, and `A)Text` without a space before an uppercase word.
LIT_START_RE = re.compile(r"^\s*([A-Za-zÑñ])(?:(?:\)-?|\.-|\.)\s+|\)(?=[A-ZÁÉÍÓÚÑ]))")
# Paragraphs that IMPO labels explicitly: `Inciso 9º - Las contribuciones ...` (Ley 13.319 art. 12)
LETTER_HEADING_RE = re.compile(r"^\s*Inciso\s+([A-Za-zÑñ])\)\s+(?!\s*del?\b)", re.I)
INCISO_LABEL_RE = re.compile(r"^\s*Inciso\s+(\d{1,2})\s*[º°]?\s*\.?\s*-", re.I)

# Previous line ended with a citation keyword (e.g. "...exigida en el artículo\n 75."),
# so a wrapped number on the next line is a cited article/law number, NOT a numeral declaration.
PREV_CITE_END_RE = re.compile(
    r"\b(?:art[íi]culos?|arts?\.|incisos?|numeral(?:es)?|ley(?:es)?|decretos?(?:-ley)?|n[º°o\.]*)$",
    re.I,
)

# Anaphoric external suffix directly after a subdivision citation (e.g. "artículo 1º del mismo").
ANAPHORIC_AFTER_RE = re.compile(
    r"^\s*(?:,\s*)?del\s+(?:mismo|citado|referido|mencionado)\b|^\s*(?:,\s*)?de\s+la\s+misma\b",
    re.I,
)

# Repealing or amending subdivision clause (split into its own kernel-checked list,
# mirroring Track A/B derogated-reference separation).
REPEAL_AMEND_SUB_RE = re.compile(
    r"\b(?:der[oó]g[au](?:se|nse)|supr[ií]m[ae](?:se|nse)|agr[eé]g[au](?:se|nse)\s+como|incorp[oó]r[ae](?:se|nse)\s+como)\b",
    re.I,
)
# Operative repeal enumeration header introducing a semicolon-separated list of repealed provisions
# (e.g. Ley 15.903 art. 592: "...quedarán derogadas las siguientes disposiciones: ...; ... inciso 3º del artículo 80 ...").
REPEAL_ENUM_HEADER_RE = re.compile(
    r"\b(?:der[oó]g[au](?:se|nse)|quedan\s+derogad[oa]s|quedar[áa]n\s+derogad[oa]s)\s+(?:las\s+siguientes\s+disposiciones|los\s+siguientes\s+art[íi]culos)\s*:",
    re.I,
)

# Prose subdivision reference:
#   "inciso 17 del artículo 168"
#   "incisos segundo y tercero del artículo 198"
#   "numeral 20) del artículo 85"
#   "numerales 1) y 2) del artículo 160.2"
#   "literales A) y C) del artículo 27"
_SUB_ORD = (
    r"(?:primer[oa]|segund[oa]|tercer[oa]|cuart[oa]|quint[oa]|sext[oa]|s[eé]ptim[oa]"
    r"|und[eé]cim[oa]|duod[eé]cim[oa]|d[eé]cimo(?:primer|segund|tercer)[oa]|octav[oa]|noven[oa]|d[eé]cim[oa]|\d{1,2}[º°o]?\)?|[A-Za-zÑñ]\)|[IVX]{2,6}\))"
)
_SUB_LIST = _SUB_ORD + r"(?:(?:\s*,\s*(?:y|e|o)\s+|\s*,\s*|\s+(?:y|e|o)\s+)" + _SUB_ORD + r")*"
SUB_CITE_RE = re.compile(
    rf"\b(incisos?|numeral(?:es)?|literal(?:es)?)\s+({_SUB_LIST})"
    r"(?:\s*,)?\s+del\s+art[íi]culo\s+(\d+(?:\.\d+|[\s\-]*(?:BIS|TER|QUATER|QUINQUIES))?)(?:[º°ª]|\b)",
    re.I,
)


# Match only a direct parent, preserving the existing check of the inciso itself.
NESTED_LITERAL_RE = re.compile(rf"\bliteral(?:es)?\s+({_SUB_LIST})(?:\s*,)?\s+del\s+$", re.I)


def _continues(kind: str, val: str, nxt: str) -> bool:
    if kind == "num":
        if val in ROMAN_INDEX or nxt in ROMAN_INDEX:
            return val in ROMAN_INDEX and nxt in ROMAN_INDEX and ROMAN_INDEX[nxt] == ROMAN_INDEX[val] + 1
        return int(nxt) == int(val) + 1
    # Lists may use either N, O or N, Ñ, O.
    return (val, nxt) in {("N", "Ñ"), ("Ñ", "O")} or ord(nxt) == ord(val) + 1


def _list_is_open(open_lists: list[tuple[str, str]], later: list[tuple[str, str]]) -> bool:
    """True if a later marker continues any open list (`A, B` ... `C`), so the text in between belongs to an item."""
    for kind, val in open_lists:
        if any(k == kind and _continues(kind, val, v) for k, v in later):
            return True
    return False


def parse_article_subdivisions(node: ParsedNode) -> tuple[int, list[str], list[str]]:
    """Flat inventory used by the bundle exporter."""
    return _article_inventory(node)[:3]


Inventory = tuple[int, list[str], list[str], list[str], list[str]]


def _article_inventory(node: ParsedNode) -> Inventory:
    """Extract `(top_level_inciso_count, numerals, literals, by_inciso, by_numeral)` from `node.raw_text`.

    - `numerals` and `literals` are extracted strictly at line starts, suppressing
      wrapped citation numbers (e.g. Constitution art. 80 `"artículo\\n75."`) and
      non-article decimal numbers (e.g. `"1.2 \\"Recursos...\\""`).
    - `incisoCount` counts top-level prose paragraphs only:
      * drops a standalone leading parenthetical rubric line (e.g. `(Del concurso...)`)
      * detects blank-line breaks, 1+ space/NBSP indented breaks after sentence end,
        and flush-left sentence-end breaks in single-newline IMPO norms
      * does NOT inflate `incisoCount` with numeral/literal list items or their
        indented sub-paragraphs.
    """
    if not node.raw_text:
        return 0, [], [], [], []
    raw = strip_html(node.raw_text).replace("\r\n", "\n").replace("\r", "\n")
    lines = raw.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return 0, [], [], [], []

    # Drop standalone leading parenthetical rubric line (never "(*)").
    if len(lines) >= 2 and RUBRIC_LINE_RE.match(lines[0]) and lines[0].strip() != "(*)":
        lines = lines[1:]
        while lines and not lines[0].strip():
            lines.pop(0)

    numerals: list[str] = []
    seen_num: set[str] = set()
    literals: list[str] = []
    seen_lit: set[str] = set()

    art_num_m = re.match(r"^(\d+)", node.nr)
    art_num_s = art_num_m.group(1) if art_num_m else ""

    line_tags: list[str] = []  # "blank" | "num" | "lit" | "text"
    line_marker_ends: list[int] = []
    markers: dict[int, tuple[str, str]] = {}  # line index -> ("num" | "lit", label)
    prev_nonempty = ""

    # Explicit headings such as Ley 17.738 art. 71. A single "Inciso G) del..."
    # at a line break is a citation, so require a series of headings.
    has_headings = "inciso " in raw.lower() and len({
        m[1].upper() for line in lines if (m := LETTER_HEADING_RE.match(line))
    }) >= 2
    romans = roman_items(lines)
    for idx, line in enumerate(lines):
        s = line.strip()
        if not s:
            line_tags.append("blank")
            line_marker_ends.append(0)
            prev_nonempty = ""
            continue
        prev_is_cite = bool(PREV_CITE_END_RE.search(prev_nonempty))
        tag = "text"
        mend = 0
        if not prev_is_cite:
            m_dot = re.match(r"^\s*(\d+)\.(\d{1,2})(?:\s+|\.-|\.)", line) if art_num_s else None
            m_num = NUM_START_RE.match(line)
            if idx in romans:
                val, mend = romans[idx]
                if val not in seen_num:
                    seen_num.add(val)
                    numerals.append(val)
                tag = "num"
                markers[idx] = ("num", val)
            elif m_dot and m_dot.group(1) == art_num_s:
                val = str(int(m_dot.group(2)))
                if val != "0" and val not in seen_num:
                    seen_num.add(val)
                    numerals.append(val)
                tag = "num"
                markers[len(line_tags)] = ("num", val)
                mend = m_dot.end()
            elif m_num:
                val = str(int(m_num.group(1)))
                if val != "0" and val not in seen_num:
                    seen_num.add(val)
                    numerals.append(val)
                tag = "num"
                markers[len(line_tags)] = ("num", val)
                mend = m_num.end()
            else:
                m_lit = LIT_START_RE.match(line) or (LETTER_HEADING_RE.match(line) if has_headings else None)
                if m_lit:
                    prev_ok = (
                        (not prev_nonempty)
                        or bool(re.search(r"[\.:;]\s*$|\(\*\)\s*$", prev_nonempty))
                        or m_lit.group(0).rstrip().endswith((")", ")-", ".-"))
                    )
                    if prev_ok:
                        val = m_lit.group(1).upper()
                        if val not in seen_lit:
                            seen_lit.add(val)
                            literals.append(val)
                        tag = "lit"
                        markers[len(line_tags)] = ("lit", val)
                        mend = m_lit.end()
        line_tags.append(tag)
        line_marker_ends.append(mend)
        prev_nonempty = s

    # Detect whether prose-to-prose transitions in this article use blank lines or indentation.
    # Before the first list, only that stretch counts: a wrapped item line followed by a blank is not a prose break.
    first_marker = min(markers, default=len(lines))

    def _has_explicit_breaks(end: int) -> bool:
        for idx in range(1, end):
            if line_tags[idx] != "text":
                continue
            if line_tags[idx - 1] == "blank":
                j = idx - 1
                while j >= 0 and line_tags[j] == "blank":
                    j -= 1
                if j >= 0 and line_tags[j] == "text":
                    return True
            if line_tags[idx - 1] == "text":
                lead = len(lines[idx]) - len(lines[idx].lstrip(" \t\xa0"))
                prev_lead = len(lines[idx - 1]) - len(lines[idx - 1].lstrip(" \t\xa0"))
                prev_s = lines[idx - 1].strip()
                # Require genuine first-line paragraph indent (not a uniformly indented block or colon-introduced list).
                if (
                    lead >= 1
                    and (prev_lead < 3 or lead > prev_lead)
                    and prev_s
                    and not prev_s.endswith(":")
                    and not prev_s.endswith("(*)")
                    and SENT_END_RE.search(prev_s)
                    and not ABBREV_END_RE.search(prev_s)
                ):
                    return True
        return False

    breaks_before_list = _has_explicit_breaks(first_marker)
    breaks_anywhere = _has_explicit_breaks(len(lines))

    scoped: list[str] = []
    by_numeral: list[str] = []
    incisos = 0
    in_list = False
    open_lists: list[tuple[str, str]] = []
    list_body_col = 0
    in_para = False
    prev_line_s = ""
    prev_was_blank = False

    for idx, (line, tag, mend) in enumerate(zip(lines, line_tags, line_marker_ends)):
        s = line.strip()
        lead = len(line) - len(line.lstrip(" \t\xa0"))
        if tag == "blank":
            in_para = False
            prev_was_blank = True
            continue
        if tag in ("num", "lit"):
            if idx in markers:
                kind, val = markers[idx]
                # Continuing an open list closes the sublists under it; any other label opens a new (sub)list
                for d, (k0, v0) in enumerate(open_lists):
                    if k0 == kind and _continues(kind, v0, val):
                        del open_lists[d:]
                        break
                if kind == "lit" and incisos:
                    scoped.append(f"{incisos}:{val}")
                if kind == "lit":
                    parent = next((v for k, v in reversed(open_lists) if k == "num"), None)
                    if parent:
                        by_numeral.append(f"{parent}:{val}")
                open_lists.append((kind, val))
            in_list = True
            list_body_col = mend
            in_para = False
            prev_line_s = s
            prev_was_blank = False
            continue
        if in_list:
            has_later_list = any(t in ("num", "lit") for t in line_tags[idx + 1 :])
            prev_ended = bool(SENT_END_RE.search(prev_line_s)) and not bool(ABBREV_END_RE.search(prev_line_s))
            exited = False
            # First-line indent ("   Se designa ...\\ndeban abonar"): a paragraph, not the hanging body of an item
            nxt = next((ln for ln in lines[idx + 1 : idx + 2] if ln.strip()), "")
            nxt_lead = len(nxt) - len(nxt.lstrip(" \t\xa0")) if nxt else lead
            first_line_indent = (
                bool(nxt)
                and line_tags[idx + 1] == "text"
                and nxt_lead < min(lead, list_body_col)
                and lead <= len(lines[0]) - len(lines[0].lstrip(" \t\xa0"))  # no deeper than the article's own opening
            )
            if not has_later_list:
                if prev_was_blank:
                    exited = True
                elif prev_ended and (lead < list_body_col or first_line_indent):
                    exited = True
            elif prev_ended and re.match(r"^[A-ZÁÉÍÓÚÑ]", s):
                # Paragraph between two separate lists (Ley 16.127 art. 32)
                later = [markers[i] for i in sorted(markers) if i > idx]
                if not _list_is_open(open_lists, later) and (
                    prev_was_blank or lead < list_body_col or first_line_indent
                ):
                    exited = True
            if exited:
                in_list = False
                open_lists = []
                incisos += 1
                in_para = True
            prev_line_s = s
            prev_was_blank = False
            continue

        if not in_para:
            incisos += 1
            in_para = True
        else:
            prev_ended = bool(SENT_END_RE.search(prev_line_s)) and not bool(ABBREV_END_RE.search(prev_line_s))
            is_break = False
            if prev_ended:
                if lead >= 1:
                    is_break = True
                elif not (breaks_before_list if idx < first_marker else breaks_anywhere):
                    if re.match(r"^[A-ZÁÉÍÓÚÑ\"\(]", s):
                        is_break = True
                elif prev_line_s == "(*)" or s == "(*)":
                    is_break = True
            elif lead >= 2 and re.match(r"^[A-ZÁÉÍÓÚÑ]", s) and re.search(r"\s{3,}\S+$", prev_line_s):
                # Indented prose paragraph resuming after a column-aligned table row (e.g. Decreto 544/003 art. 11)
                is_break = True
            if is_break:
                incisos += 1
        prev_line_s = s
        prev_was_blank = False

    labels = [int(m.group(1)) for m in map(INCISO_LABEL_RE.match, lines) if m]
    if len(labels) >= 2 and labels == list(range(1, len(labels) + 1)):
        incisos = len(labels)

    inciso_count = max(1, incisos) if (incisos > 0 or numerals or literals) else 0
    return inciso_count, numerals, literals, scoped, by_numeral


def _expand_sub_labels(sub_kind: str, raw_expr: str) -> list[str]:
    parts = re.split(r"(?:\s*,\s*(?:y|e|o)\s+|\s*,\s*|\s+\b(?:y|e|o)\b\s+)", raw_expr.strip(), flags=re.I)
    out: list[str] = []
    for p in parts:
        # fold strips the tilde and would merge Ñ with N.
        token = p.strip()
        if re.fullmatch(r"[a-zA-ZñÑ]\)", token):
            out.append(token[0].upper())
        elif sub_kind == "numeral" and token.endswith(")") and token[:-1].upper() in ROMAN_INDEX:
            out.append(token[:-1].upper())
        elif sub_kind != "literal":
            tok = fold(token).rstrip(")").strip()
            if tok in ORDINAL_TO_NUM:
                out.append(ORDINAL_TO_NUM[tok])
            elif tok.isdigit():
                out.append(str(int(tok)))
    return out


def _citation_checks(m: re.Match[str]) -> tuple[int, list[tuple[str, str]]]:
    """Return the full citation start and one check per label, including its parent."""
    keyword = m.group(1).lower()
    kind = keyword.removesuffix("s") if keyword.startswith("inciso") else keyword.removesuffix("es")
    labels = _expand_sub_labels(kind, m.group(2))
    checks = [(kind, label) for label in labels]
    if keyword in ("inciso", "numeral") and len(labels) == 1 and (
        labels[0].isdigit() or (keyword == "numeral" and labels[0] in ROMAN_INDEX)
    ):
        nested = NESTED_LITERAL_RE.search(m.string, 0, m.start())
        if nested:
            checks.extend(
                ("literalIn" + kind.capitalize(), f"{labels[0]}:{lit}")
                for lit in _expand_sub_labels("literal", nested.group(1))
            )
            return nested.start(), checks
    return m.start(), checks


def _render_article_subs(norm_id: str, nr: str, inventory: Inventory) -> str:
    inc, *lists = inventory
    fields = ["[" + ", ".join(lean_str(x) for x in labels) + "]" for labels in lists]
    return f"⟨{lean_str(norm_id)}, {lean_str(nr)}, nat_lit {inc}, {', '.join(fields)}⟩"


def _render_sub_fault(r: dict[str, Any]) -> str:
    sk_lean = f".{r['sub_kind']}"
    return (
        f"⟨{lean_str(r['src_norm'])}, {lean_str(r['src_nr'])}, "
        f"{lean_str(r['tgt_norm'])}, {lean_str(r['tgt_nr'])}, {sk_lean}, "
        f"{lean_str(r['sub_label'])}⟩"
    )


FAULT_CHUNK = 16


def _fault_theorems(prefix: str, refs_name: str, fault_exprs: list[str]) -> list[str]:
    """Exact fault list (as chunks) plus one absence theorem per chunk.

    One `subFaultsAbsentIn` theorem per chunk of FAULT_CHUNK faults keeps the
    kernel's memory bounded (a single theorem over all faults needed ~13 GB).
    """
    tree = f"{prefix}SubsTree"
    chunks = [fault_exprs[i:i + FAULT_CHUNK] for i in range(0, len(fault_exprs), FAULT_CHUNK)]
    out: list[str] = []
    for k, chunk in enumerate(chunks):
        out += [f"def {refs_name}_faultChunk_{k} : List SubFault := [{', '.join(chunk)}]", ""]
    rhs = " ++ ".join(f"{refs_name}_faultChunk_{k}" for k in range(len(chunks))) or "[]"
    out += [f"theorem {refs_name}_faults : subFaults {tree} {refs_name} = {rhs} := by decide +kernel", ""]
    for k in range(len(chunks)):
        out += [f"theorem {refs_name}_faults_absent_{k} : subFaultsAbsentIn {tree} {refs_name}_faultChunk_{k} = true := by decide +kernel", ""]
    return out


def emit_subdivisions_module(
    namespace: str,
    prefix: str,
    art_items: list[tuple[tuple[str, str], Inventory]],
    refs: list[dict[str, Any]],
    out_path: Path,
    repeal_refs: list[dict[str, Any]] | None = None,
) -> tuple[int, int, int, int, int]:
    """Emit a Lean module with kernel-checked `subFaults` and `subNumeralAliases` theorems."""
    codes = heap_codes(len(art_items))
    key_to_code = {k: c for (k, _), c in zip(art_items, codes)}

    def _encode_refs(ref_list: list[dict[str, Any]]) -> tuple[list[str], list[str], list[str]]:
        r_exprs: list[str] = []
        f_exprs: list[str] = []
        a_exprs: list[str] = []
        for r in ref_list:
            key = (r["tgt_norm"], r["tgt_nr"])
            pos = key_to_code.get(key, 0)
            sk_lean = f".{r['sub_kind']}"
            r_exprs.append(
                f"⟨{lean_str(r['src_norm'])}, {lean_str(r['src_nr'])}, "
                f"{lean_str(r['tgt_norm'])}, {lean_str(r['tgt_nr'])}, {sk_lean}, "
                f"{lean_str(r['sub_label'])}, nat_lit {pos}⟩"
            )
            if r["match"] == "missing":
                f_exprs.append(_render_sub_fault(r))
            elif r["match"] == "incisoAsNumeral":
                a_exprs.append(_render_sub_fault(r))
        return r_exprs, f_exprs, a_exprs

    ref_exprs, fault_exprs, alias_exprs = _encode_refs(refs)
    rep_exprs, rep_fault_exprs, _ = _encode_refs(repeal_refs or [])

    letter_aliases = [_render_sub_fault(r) for r in refs if r["match"] in ("incisoAsLiteral", "numeralAsLiteral")]
    lines = [
        "-- Generated by tools/check_subdivisions.py. Do not edit.",
        "import UyLaw.Subdivisions",
        "set_option maxRecDepth 100000",
        "set_option maxHeartbeats 0",
        "",
        f"namespace {namespace}",
        "open UyLaw",
        "",
    ]
    lines.extend(
        emit_balanced_tree(
            f"{prefix}SubsTree",
            "ArticleSubs",
            art_items,
            lambda kv: _render_article_subs(kv[0][0], kv[0][1], kv[1]),
            chunk=256,
        )
    )
    lines.extend(
        [
            "",
            f"def {prefix}SubRefs : List SubRef := [{', '.join(ref_exprs)}]",
            "",
            *_fault_theorems(prefix, f"{prefix}SubRefs", fault_exprs),
            f"theorem {prefix}SubRefs_literalAliases : subLiteralAliases {prefix}SubsTree {prefix}SubRefs = [{', '.join(letter_aliases)}] := by decide +kernel",
            "",
            f"theorem {prefix}SubRefs_numeralAliases : subNumeralAliases {prefix}SubsTree {prefix}SubRefs = [{', '.join(alias_exprs)}] := by decide +kernel",
        ]
    )
    if repeal_refs is not None:
        lines.extend(
            [
                "",
                f"def {prefix}SubRepealRefs : List SubRef := [{', '.join(rep_exprs)}]",
                "",
                *_fault_theorems(prefix, f"{prefix}SubRepealRefs", rep_fault_exprs)[:-1],
            ]
        )
    lines.extend(["", f"end {namespace}"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(ref_exprs), len(fault_exprs), len(alias_exprs), len(rep_exprs), len(rep_fault_exprs)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--phase", type=int, default=4, choices=[1, 2, 3, 4])
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    ap.add_argument("--catalog-dir", type=Path, default=ROOT / "catalog")
    args = ap.parse_args()

    in_scope = PHASE_IN_SCOPE_BASES[2] if args.phase >= 3 else PHASE_IN_SCOPE_BASES[args.phase]
    norm_ids, loc_map = resolve_phase_norms(
        args.phase,
        args.cache_dir,
        catalog_path=args.catalog_dir / "norms.json",
    )
    in_scope_norms = set(norm_ids)
    law_index = load_law_index(args.catalog_dir) if args.phase >= 3 else {}

    parsed_map: dict[str, ParsedNorm] = {nid: load_cached_norm(loc_map[nid], nid) for nid in norm_ids}
    subs_index: dict[str, dict[str, Inventory]] = {}
    for nid, norm in parsed_map.items():
        art_map: dict[str, Inventory] = {}
        for nd in norm.nodes:
            if nd.kind == "articulo" and nd.live:
                art_map[nd.nr] = _article_inventory(nd)
        subs_index[nid] = art_map

    known_articles = {
        nid: {nd.nr for nd in norm.nodes if nd.kind in ("articulo", "disposicion")} for nid, norm in parsed_map.items()
    }
    active_refs: list[dict[str, Any]] = []
    repeal_refs: list[dict[str, Any]] = []
    fault_rows: list[dict[str, Any]] = []
    repeal_fault_rows: list[dict[str, Any]] = []
    by_kind: Counter[str] = Counter()
    faults_by_kind: Counter[str] = Counter()
    match_counts: Counter[str] = Counter()

    for nid in norm_ids:
        norm = parsed_map[nid]
        host_has_titles = any(nd.kind == "titulo" for nd in norm.nodes)
        for nd in norm.nodes:
            if nd.kind != "articulo" or not nd.live or nd.collapsed or not nd.raw_text:
                continue
            plain = re.sub(r"\s+", " ", strip_html(nd.raw_text)).strip()
            if AMENDING_COLLAPSED_LEAD_RE.match(plain):
                continue
            plain = FUENTE_CREDIT_RE.sub("", plain).strip()
            plain = EMBEDDED_REPLACEMENT_RE.sub("", plain).strip()
            plain_bind = re.sub(r"\b(N[º°o\.]+)(\d)", r"\1 \2", plain)

            for m in SUB_CITE_RE.finditer(plain_bind):
                start, checks = _citation_checks(m)
                raw_nr = re.sub(r"\s+", "-", m.group(3).upper().strip())
                before = _clause_before(plain_bind, start)
                # Budget "Programa 10, Inciso 7" names an agency, not a prose paragraph.
                if (m[1].lower() == "inciso" and m[2].isdigit()
                        and re.search(r"\bPrograma\s+\d+\s*,\s*$", before, re.I)):
                    continue
                after = _clause_after(plain_bind, m.end())
                after_sent = _clause_after(plain_bind, m.end(), stop_at_semicolon=False)
                if ANAPHORIC_AFTER_RE.match(after):
                    continue
                tgt_norm, _is_int, in_sc = _resolve_binding(
                    nid,
                    before,
                    after,
                    in_scope,
                    in_scope_norms,
                    law_index,
                    regulated_norm_id=norm.regulated_norm_id,
                    after_sentence=after_sent,
                    after_loose=_clause_after_loose(plain_bind, m.end()),
                    host_has_titles=host_has_titles,
                    src_years=citation_year_range(norm, nd, plain_bind, start),
                )
                if not in_sc or tgt_norm not in subs_index:
                    continue
                if "." in raw_nr:
                    if re.match(r"^\d+\.\d{3}$", raw_nr):
                        tgt_nr = raw_nr.replace(".", "")
                    else:
                        dash_nr = raw_nr.replace(".", "-")
                        tgt_nr = dash_nr if dash_nr in subs_index[tgt_norm] else raw_nr.split(".", 1)[0]
                else:
                    tgt_nr = _resolve_series_nr(
                        raw_nr, tgt_norm, known_articles, src_nr=nd.nr if tgt_norm == nid else ""
                    )
                tgt_art = subs_index[tgt_norm].get(tgt_nr)
                if tgt_art is None:
                    # Target article itself missing or repealed -> covered by article-level Track B
                    continue
                inc_cnt, nums, lits, scoped, by_numeral = tgt_art
                snippet = plain_bind[max(0, start - 20) : min(len(plain_bind), m.end() + 35)].strip()
                sent_before = re.split(r"(?<![A-Z0-9])\.\s+", plain_bind[:start])[-1]
                is_repeal_clause = bool(
                    REPEAL_AMEND_SUB_RE.search(before) or REPEAL_ENUM_HEADER_RE.search(sent_before)
                )
                inventories = {"literalInInciso": scoped, "literalInNumeral": by_numeral}
                for sub_kind, lbl in checks:
                    if sub_kind == "inciso":
                        idx_n = int(lbl) if lbl.isdigit() else 0
                        if 1 <= idx_n <= inc_cnt:
                            match_kind = "exactInciso"
                        elif lbl in lits:
                            match_kind = "incisoAsLiteral"
                        elif lbl in nums:
                            match_kind = "incisoAsNumeral"
                        else:
                            match_kind = "missing"
                    elif sub_kind == "numeral":
                        match_kind = "exactNumeral" if lbl in nums else ("numeralAsLiteral" if lbl in lits else "missing")
                    elif sub_kind == "literalInNumeral":
                        match_kind = "exactLiteralInNumeral" if lbl in by_numeral else "missing"
                    elif sub_kind == "literalInInciso":
                        match_kind = "exactLiteralInInciso" if lbl in scoped else "missing"
                    else:
                        match_kind = "exactLiteral" if lbl in lits else "missing"

                    by_kind[sub_kind] += 1
                    match_counts[match_kind] += 1
                    rec = {
                        "src_norm": nid,
                        "src_nr": nd.nr,
                        "tgt_norm": tgt_norm,
                        "tgt_nr": tgt_nr,
                        "sub_kind": sub_kind,
                        "sub_label": lbl,
                        "match": match_kind,
                        "snippet": snippet,
                    }
                    fault_row = {
                        "src_norm": nid,
                        "src_nr": nd.nr,
                        "target_norm": tgt_norm,
                        "target_nr": tgt_nr,
                        "sub_kind": sub_kind,
                        "sub_label": lbl,
                        "target_incisos": inc_cnt,
                        "target_numerals": " ".join(nums),
                        "target_literals": " ".join(inventories.get(sub_kind, lits)),
                        "snippet": snippet,
                    }
                    if is_repeal_clause:
                        repeal_refs.append(rec)
                        if match_kind == "missing":
                            repeal_fault_rows.append(fault_row)
                    else:
                        active_refs.append(rec)
                        if match_kind == "missing":
                            faults_by_kind[sub_kind] += 1
                            fault_rows.append(fault_row)

    all_refs = active_refs + repeal_refs

    # 1. Emit kernel-checked Constitution subdivision module (all 332 Constitution articles)
    const_id = "constitucion/1967-1967"
    const_items = sorted(
        [((const_id, nr), val) for nr, val in subs_index[const_id].items()],
        key=lambda kv: kv[0],
    )
    const_refs = [r for r in active_refs if r["tgt_norm"] == const_id]
    const_n, const_faults, const_aliases, _, _ = emit_subdivisions_module(
        "UyLaw.Rules.ConstSubdivisions",
        "const",
        const_items,
        const_refs,
        ROOT / "UyLaw" / "Rules" / "ConstSubdivisions.lean",
    )

    # 2. Emit kernel-checked slice-wide subdivision module (every referenced article across all in-scope norms)
    referenced_keys = sorted({(r["tgt_norm"], r["tgt_nr"]) for r in all_refs})
    corpus_items = [(k, subs_index[k[0]][k[1]]) for k in referenced_keys]
    corpus_n, corpus_faults, corpus_aliases, corpus_rep_n, corpus_rep_faults = emit_subdivisions_module(
        "UyLaw.Rules.CorpusSubdivisions",
        "corpus",
        corpus_items,
        active_refs,
        ROOT / "UyLaw" / "Rules" / "CorpusSubdivisions.lean",
        repeal_refs=repeal_refs,
    )

    res_dir = ROOT / "results"
    res_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "phase": args.phase,
        "norms_scanned": len(norm_ids),
        "total_subdivision_refs": len(all_refs),
        "active_subdivision_refs": len(active_refs),
        "repeal_clause_subdivision_refs": len(repeal_refs),
        "total_subdivision_faults": len(fault_rows),
        "repeal_clause_subdivision_faults": len(repeal_fault_rows),
        "by_kind": dict(sorted(by_kind.items())),
        "by_match": dict(sorted(match_counts.items())),
        "faults_by_kind": dict(sorted(faults_by_kind.items())),
        "constitution_kernel_checked_refs": const_n,
        "constitution_kernel_faults": const_faults,
        "constitution_kernel_numeral_aliases": const_aliases,
        "corpus_kernel_checked_refs": corpus_n + corpus_rep_n,
        "corpus_kernel_checked_articles": len(corpus_items),
        "corpus_kernel_faults": corpus_faults,
        "corpus_kernel_repeal_faults": corpus_rep_faults,
        "corpus_kernel_numeral_aliases": corpus_aliases,
    }
    (res_dir / "subdivision_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    csv_fields = [
        "src_norm", "src_nr", "target_norm", "target_nr",
        "sub_kind", "sub_label", "target_incisos", "target_numerals", "target_literals", "snippet",
    ]
    with (res_dir / "subdivision_faults.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=csv_fields)
        w.writeheader()
        for r in fault_rows:
            w.writerow(r)
    with (res_dir / "subdivision_repeal_faults.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=csv_fields)
        w.writeheader()
        for r in repeal_fault_rows:
            w.writerow(r)

    print(
        f"check_subdivisions: OK ({corpus_n + corpus_rep_n} slice refs kernel-emitted across {len(corpus_items)} articles: "
        f"{corpus_n} active / {corpus_faults} faults / {corpus_aliases} incisoAsNumeral aliases, "
        f"{corpus_rep_n} repeal-amend / {corpus_rep_faults} faults; "
        f"Constitution: {const_n} refs / {const_faults} faults / {const_aliases} aliases)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
