#!/usr/bin/env python3
"""IMPO JSON parser implementing MODEL.md rules M-01 through M-13, M-16, and M-19.

Turns raw IMPO `?json=true` bytes into a structured `ParsedNorm` with:
  * M-01: UTF-8 -> Latin-1 decoding, strict=False JSON, NFC normalization, mojibake guard
  * M-02: Key alias table (keeping norm_refs_html vs norm_refs_url separate) + unknown_key log
  * M-03: Active heading stack over `titulosArticulo` (`<br>`-split), deduplicated by full path
  * M-04: Numeric `secArticulo > nroArticulo` range expansion with `fromRange` provenance
  * M-05: Single-blob unsplit norm detection and sequential provision splitting (A)..Z''))
  * M-11: Normalized article / provision labels (`14-BIS`, `V'`, `Z''`)
  * M-12: Liveness (`live = false` on `Derogado/s por:` or repeal stub)
  * M-13: Collapsed amending articles (`(Título).- (*)` or `(*)`)
  * M-16: Informational `subs` extraction (`1° 2° A B`)
"""

from __future__ import annotations

import gzip
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from impo_common import (
    SPANISH_ORDINALS,
    ROMAN_INDEX,
    fold,
    nfc,
    norm_base,
    normalize_article_nr,
    parse_impo_href,
    strip_html,
)

# ---------------------------------------------------------------------------
# M-01 mojibake patterns (double-encoded UTF-8 read as Latin-1)
# ---------------------------------------------------------------------------

MOJIBAKE_RE = re.compile(r"Ã[¡©­³º±]|Â[º°ª¡¿]")

# ---------------------------------------------------------------------------
# M-02 key alias tables and known keys
# ---------------------------------------------------------------------------

TOP_ALIASES: dict[str, tuple[str, ...]] = {
    "norm_refs_html": ("referenciasNorma",),
    "norm_refs_url": ("urlReferenciasTodaLaNorma", "urlReferenciasNorma"),
}

ARTICLE_ALIASES: dict[str, tuple[str, ...]] = {
    "notes": ("notasArticulo",),
    "editorial_notes": ("notasDelArticulo",),
    "article_refs_url": ("urlReferenciasArticulo", "urlReferenciasAlArticulo"),
    "article_refs_html": ("referenciasAlArticulo",),
}

KNOWN_TOP_KEYS: set[str] = {
    "tipoNorma",
    "nroNorma",
    "anioNorma",
    "secNorma",
    "nombreNorma",
    "leyenda",
    "urlVerImagen",
    "urlVerOriginal",
    "urlImagenArmandUgon",
    "tomoArmandUgon",
    "paginaInicialArmandUgon",
    "paginaFinalArmandUgon",
    "fechaPromulgacion",
    "fechaPublicacion",
    "obsPublicacion",
    "paginaDiar",
    "carillaDiar",
    "carillaDiarFin",
    "cantidadPub",
    "fechaUltimaPub",
    "ultimaPubCarillaInicial",
    "ultimaPubCarillaFin",
    "RNLD",
    "tituloDiar",
    "vistos",
    "firmantes",
    "indexacionNorma",
    "camposNorma",
    "articulos",
    *(k for ks in TOP_ALIASES.values() for k in ks),
}

KNOWN_ARTICLE_KEYS: set[str] = {
    "nroArticulo",
    "secArticulo",
    "titulosArticulo",
    "tituloArticulo",
    "nombreArticulo",
    "urlArticulo",
    "urlTodaLaNorma",
    "indexacionArticulo",
    "campos",
    "textoArticulo",
    *(k for ks in ARTICLE_ALIASES.values() for k in ks),
}

# ---------------------------------------------------------------------------
# M-03 heading keywords
# ---------------------------------------------------------------------------

HEADING_KEYWORDS: dict[str, str] = {
    "parte": "parte",
    "libro": "libro",
    "seccion": "seccion",
    "titulo": "titulo",
    "capitulo": "capitulo",
    "subseccion": "subseccion",
    "sub seccion": "subseccion",
    "sub-seccion": "subseccion",
    "parrafo": "parrafo",
    "inciso": "inciso",
    "iniciso": "inciso",
}

# Default Uruguayan legislative container ranks (lower = broader container).
# Adjusted per-norm when a single `titulosArticulo` explicitly nests A <br> B
# (e.g. Constitution has SECCION > CAPITULO, whereas some Codes have TITULO > CAPITULO > SECCION).
DEFAULT_HEADING_RANK: dict[str, int] = {
    "parte": 10,
    "libro": 20,
    "titulo": 30,
    "seccion": 35,
    "capitulo": 40,
    "subseccion": 50,
    "parrafo": 60,
    "inciso": 70,
    "encabezado": 90,
}

HEADING_RE = re.compile(
    r"^(?:"
    r"(PARTE|LIBRO|SECCI[OÓ]N|T[IÍ]TULO|CAP[IÍ]TULO|SUB[\s\-]?SECCI[OÓ]N|P[AÁ]RRAFO|IN[I]?CISO)\s+"
    r"([IVXLCDM]+|[0-9]+|PRELIMINAR|FINAL|[UÚ]NIC[OA]|PRIMER[OA]|SEGUND[OA]|TERCER[OA]|CUART[OA]|QUINT[OA]|SEXT[OA]|S[EÉ]PTIM[OA]|OCTAV[OA]|NOVEN[OA]|D[EÉ]CIM[OA])"
    r"|(PRIMER[OA]|SEGUND[OA]|TERCER[OA]|CUART[OA]|QUINT[OA]|[UÚ]NIC[OA])\s+(PARTE|LIBRO|SECCI[OÓ]N|T[IÍ]TULO|CAP[IÍ]TULO)"
    r")"
    r"(?:\s*[-–—:.]\s*(.*)|\s+(.*))?$",
    re.I,
)

# ---------------------------------------------------------------------------
# M-05 single-blob provision header pattern
# ---------------------------------------------------------------------------

BLOB_LETTER_RE = re.compile(r"^\s*([A-Z])([´'\u2019\"]*)\)\s+(.*)$")

# ---------------------------------------------------------------------------
# M-12 repeal & M-13 collapsed amending patterns
# ---------------------------------------------------------------------------

DEROGADO_HEADER_RE = re.compile(r"<(?:b|strong)\b[^>]*>(.*?)</(?:b|strong)>", re.S | re.I)
REPEAL_STUB_RE = re.compile(
    r"^(?:"
    r"\(?derogad[oa]s?\.?\)?\.?"
    r"|derogad[oa]s?\s+(?:por|en\s+virtud\s+del?|los\s+art[íi]culos?|los\s+arts\.?)\b.*"
    r"|los\s+art[íi]culos?\s+\d+.*\bhan\s+sido\s+derogad[oa]s?\b.*"
    r"|suprimid[oa]s?\b.*"
    r")$",
    re.I | re.S,
)
COLLAPSED_RE = re.compile(r"^(?:\([^)]*\)\s*[.\-–—]*\s*)?\(\s*\*\s*\)\s*$", re.S)
ROMAN_CHAPTER_RE = re.compile(r"^([IVXLCDM]+)\s*(?:[-–—]|\.)\s+\S")
NOTE_TOKEN_RE = re.compile(r"(<(?:b|strong)\b[^>]*>.*?</(?:b|strong)>|<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>)", re.S | re.I)
YEAR_4_RE = re.compile(r"/\d+-(\d{4})\b")
TEXT_DATE_4_RE = re.compile(r"\b(?:18\d{2}|19\d{2}|20\d{2})\b")
TEXT_DATE_SHORT_RE = re.compile(r"\b\d{1,2}\.\d{1,2}\.(\d{2})\b")

# ---------------------------------------------------------------------------
# M-16 subdivision label extraction (informational)
# ---------------------------------------------------------------------------

SUB_LINE_RE = re.compile(
    r"^\s*(\d{1,2}\s*(?:[º°]|\.?o\b)?\)(?=\s|[A-Za-zÁÉÍÓÚÑáéíóúñ])"
    r"|\d{1,2}\s*[º°](?:\s|\.\s|-\s)|\d{1,2}-(?=[A-ZÁÉÍÓÚÑ])"
    r"|[A-Za-zÑñ]\)(?:-?\s|(?=[A-ZÁÉÍÓÚÑ])))"
)
_ROMAN_ITEM_RE = re.compile(r"^\s*([IVX]+|[ivx]+)([.)])(?:\s+|(?=[A-ZÁÉÍÓÚÑ]))")


def roman_items(lines: list[str]) -> dict[int, tuple[str, int]]:
    """Recognize sequential Roman lists, leaving isolated I), V) and X) as letters."""
    result: dict[int, tuple[str, int]] = {}
    last: dict[tuple[str, bool], tuple[int, str, int]] = {}
    for idx, line in enumerate(lines):
        m = _ROMAN_ITEM_RE.match(line)
        if not m or (label := m[1].upper()) not in ROMAN_INDEX:
            continue
        style = (m[2], m[1].isupper())
        prev = last.get(style)
        if prev and ROMAN_INDEX[label] == ROMAN_INDEX[prev[1]] + 1:
            result[prev[0]] = (prev[1], prev[2])
            result[idx] = (label, m.end())
        last[style] = (idx, label, m.end())
    return result


# Documented per-norm historical IMPO article-number aliases (where legislation cites
# the enactment label, e.g. CP "279 B" from Ley 14.068 art. 17, while consolidated IMPO
# stores the article under a different canonical key such as "279-BIS").
NORM_ARTICLE_ALIASES: dict[str, dict[tuple[str, str], tuple[str, str]]] = {
    "codigo-penal/9155-1933": {
        ("articulo", "279-B"): ("articulo", "279-BIS"),
    },
}


@dataclass
class ParsedNode:
    """One structural node in document order (before heap-code assignment)."""

    index: int  # 0-based document-order index
    kind: str  # seccion, capitulo, libro, titulo, articulo, disposicion, encabezado, ...
    nr: str
    parent_idx: int | None  # document-order index of parent container, or None for root
    live: bool
    subs: str
    heading_title: str = ""
    raw_text: str = ""
    raw_notes: str = ""
    collapsed: bool = False
    from_range: bool = False
    repealed_by_note: bool = False
    repeal_year: int | None = None
    last_mod_year: int | None = None
    note_cited_norms: frozenset[str] = field(default_factory=frozenset)
    repeal_stub_text: str = ""


@dataclass
class ParseDiagnostics:
    encoding: str = ""
    encoding_suspect: bool = False
    unknown_top_keys: list[str] = field(default_factory=list)
    unknown_article_keys: list[str] = field(default_factory=list)
    unrecognized_headings: list[str] = field(default_factory=list)
    inferred_chapters: list[str] = field(default_factory=list)
    expanded_ranges: list[tuple[str, str]] = field(default_factory=list)
    overlapping_ranges: list[tuple[str, str]] = field(default_factory=list)
    range_not_repealed: list[tuple[str, str]] = field(default_factory=list)
    range_unparsed: list[tuple[str, str]] = field(default_factory=list)
    is_blob: bool = False
    blob_gaps: list[str] = field(default_factory=list)
    collapsed_count: int = 0
    collapsed_unexplained: list[str] = field(default_factory=list)
    duplicate_keys: list[tuple[str, str, int | None]] = field(default_factory=list)


@dataclass
class ParsedNorm:
    norm_id: str
    tipo: str
    nro: str
    anio: int
    nombre: str
    promulgacion: str
    publicacion: str
    norm_refs_html: str
    norm_refs_url: str
    nodes: list[ParsedNode]
    diagnostics: ParseDiagnostics
    url_aliases: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)
    regulated_norm_id: str | None = None


def infer_tipo(norm_id: str, raw_tipo: str) -> str:
    base = norm_base(norm_id)
    if base in ("constitucion", "disposiciones-transitorias-especiales-constitucion"):
        return "constitucion"
    if base.startswith("codigo-") or base.startswith("tocaf") or base.startswith("texto-ordenado"):
        return "codigo"
    if base == "decretos-ley":
        return "decreto-ley"
    if base == "leyes":
        return "ley"
    if base == "decretos":
        return "decreto"
    return fold(raw_tipo) or base


def infer_nro_anio(norm_id: str, data: dict[str, Any]) -> tuple[str, int]:
    doc_part = norm_id.split("/", 1)[1] if "/" in norm_id else ""
    nro = str(data.get("nroNorma") or "").strip()
    anio_raw = data.get("anioNorma")
    anio = int(anio_raw) if isinstance(anio_raw, int) else 0
    if not nro and "-" in doc_part:
        nro = doc_part.split("-", 1)[0]
    if not anio and "-" in doc_part:
        tail = doc_part.split("-", 1)[1]
        if tail.isdigit():
            anio = int(tail)
    return nro, anio


def normalize_date_iso(raw: str | None) -> str:
    """Convert DD/MM/YYYY to YYYY-MM-DD when possible."""
    if not raw:
        return ""
    s = raw.strip()
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", s)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return s


def resolve_alias(record: dict[str, Any], aliases: tuple[str, ...], field_name: str, norm_id: str) -> str:
    """M-02 alias resolver: fails loudly if two aliases carry different non-empty values."""
    vals: dict[str, str] = {}
    for key in aliases:
        v = record.get(key)
        if v is not None and str(v).strip() != "":
            vals[key] = nfc(str(v))
    unique = set(vals.values())
    if len(unique) > 1:
        raise ValueError(f"{norm_id}: conflicting alias values for {field_name}: {list(vals.keys())}")
    return next(iter(unique), "")


def decode_raw_json(raw: bytes, norm_id: str) -> tuple[dict[str, Any], str, bool]:
    """M-01 decoder: strict UTF-8 first, then Latin-1; strict=False JSON; NFC + mojibake guard."""
    try:
        text = raw.decode("utf-8")
        encoding = "utf-8"
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
        encoding = "latin-1"

    text = nfc(text)
    suspect = bool(MOJIBAKE_RE.search(text))
    data = json.loads(text, strict=False)
    if not isinstance(data, dict):
        raise ValueError(f"{norm_id}: top-level IMPO JSON is not an object")
    return data, encoding, suspect


def parse_heading_part(part: str) -> tuple[str, str, str]:
    """Parse one `<br>`-split heading part into `(kind, nr, title)`.

    Examples:
      'SECCION I - DE LA NACION Y SU SOBERANIA' -> ('seccion', 'I', 'DE LA NACION Y SU SOBERANIA')
      'CAPITULO UNICO'                          -> ('capitulo', 'UNICO', '')
      'LIBRO PRIMERO - DE LAS PERSONAS'         -> ('libro', 'I', 'DE LAS PERSONAS')
    """
    clean = re.sub(r"\s+", " ", strip_html(part)).strip()
    m = HEADING_RE.match(clean)
    if not m:
        return "encabezado", clean, clean
    if m.group(1):
        kw = HEADING_KEYWORDS[fold(m.group(1))]
        raw_ord = fold(m.group(2)).upper()
    else:
        kw = HEADING_KEYWORDS[fold(m.group(4))]
        raw_ord = fold(m.group(3)).upper()
    # Budgetary Incisos ("INCISO 02", "INCISO 11") are always numbered in Arabic
    # numerals in Uruguayan budget laws, never Roman.
    if kw == "inciso" and raw_ord.isdigit():
        ord_norm = str(int(raw_ord))
    else:
        ord_norm = SPANISH_ORDINALS.get(raw_ord, raw_ord)
    title = (m.group(5) or m.group(6) or "").strip()
    return kw, ord_norm, title


def extract_regulated_norm_id(norm_refs_html: str) -> str | None:
    """Return the unique regulated `norm_id` from IMPO `referenciasNorma` when the
    norm carries a `<b>Reglamentario/a de:</b>` entry pointing to exactly one norm.
    """
    from impo_common import parse_impo_href

    if not norm_refs_html:
        return None
    targets: set[str] = set()
    for entry in _iter_note_entries(norm_refs_html):
        m = DEROGADO_HEADER_RE.search(entry)
        if not m:
            continue
        hdr = fold(strip_html(m.group(1))).rstrip(":").strip()
        if hdr.startswith("reglamentari") and "de" in hdr:
            for am in re.finditer(r"<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>", entry[m.end() :], re.I):
                tgt_norm, _ = parse_impo_href(am.group(1))
                if tgt_norm:
                    targets.add(tgt_norm)
    return next(iter(targets)) if len(targets) == 1 else None


def _iter_note_entries(notes_html: str) -> list[str]:
    """Split IMPO `notasArticulo` HTML into logical note entries.

    IMPO separates distinct note entries with `<br>` or a newline starting a new
    `<b>...</b>` header, while wrapping long single entries across physical `\\r\\n`
    lines (so `<b>Derogado/s por:</b>` and its `<a href=...>` link frequently sit
    on consecutive physical lines).
    """
    if not notes_html:
        return []
    entries: list[str] = []
    for br_block in re.split(r"<br\s*/?>", notes_html, flags=re.I):
        cur: list[str] = []
        for line in br_block.splitlines():
            if cur and re.search(r"<(?:b|strong)\b", line, re.I):
                entries.append("\n".join(cur))
                cur = [line]
            else:
                cur.append(line)
        if cur:
            entries.append("\n".join(cur))
    return entries


def has_derogado_header(
    notes_html: str,
    *,
    allow_prefixed: bool = False,
    allow_prior_when_collapsed: bool = False,
) -> bool:
    """M-12: True iff `notasArticulo` has a whole-article `Derogado/s por:`,
    `Suprimido/s por:`, or `Redacción derogada por:` bold header at entry start
    (no partial-repeal prefix like `Inciso 3º)`, `Numeral 6º)`, or `Anteriormente`
    before `<b>`) with at least one link. When `allow_prior_when_collapsed=True`
    (article body is collapsed `(*)` with no operative text left and no later
    reinstatement/redaction note), a whole-article `Derogado anteriormente por:`
    also counts as repealed. When `allow_prefixed=True`, a topic prefix like
    `Pena de destierro <b>derogado/s por:</b>` also counts.
    """
    has_prior_repeal = False
    has_current_redaction_or_reinstatement = False
    for entry in _iter_note_entries(notes_html):
        m = DEROGADO_HEADER_RE.search(entry)
        if not m:
            continue
        before_b = strip_html(entry[: m.start()]).strip()
        if before_b and not allow_prefixed:
            continue
        if before_b and "anteriormente" in fold(before_b):
            continue
        hdr = fold(strip_html(m.group(1))).rstrip(":").strip()
        has_link = bool(re.search(r"<a\s+[^>]*href=", entry[m.end() :], re.I))
        if not has_link:
            continue
        if (
            (hdr.startswith("derogado") or hdr.startswith("suprimido") or hdr.startswith("redaccion derogada"))
            and "por" in hdr
            and "anteriormente" not in hdr
        ):
            return True
        if (
            allow_prior_when_collapsed
            and not before_b
            and (hdr.startswith("derogado") or hdr.startswith("suprimido"))
            and "anteriormente" in hdr
            and "por" in hdr
        ):
            has_prior_repeal = True
        if not before_b and (
            (hdr.startswith("redaccion dada") and "anteriormente" not in hdr)
            or hdr.startswith("reincorporad")
            or hdr.startswith("restablecid")
        ):
            has_current_redaction_or_reinstatement = True
    return has_prior_repeal and not has_current_redaction_or_reinstatement


def has_mod_header(notes_html: str) -> bool:
    """M-13 cross-check: does `notasArticulo` carry an amending header?"""
    for m in DEROGADO_HEADER_RE.finditer(notes_html or ""):
        hdr = fold(strip_html(m.group(1))).rstrip(":").strip()
        if "dio nueva redaccion a" in hdr or "agrego a" in hdr or "derogo" in hdr or "sustituy" in hdr:
            return True
    return False


def _extract_temporal_note_meta(
    raw_notes: str,
    plain_text: str,
    live: bool,
) -> tuple[int | None, int | None, frozenset[str]]:
    """Extract `(repeal_year, last_mod_year, note_cited_norms)` from an article's notes and stub text."""
    from impo_common import parse_impo_href

    repeal_years: list[int] = []
    mod_years: list[int] = []
    cited: set[str] = set()
    for line in _iter_note_entries(raw_notes):
        hm = DEROGADO_HEADER_RE.search(line)
        cur_hdr = fold(strip_html(hm.group(1))).rstrip(":").strip() if hm else ""
        before_b = strip_html(line[: hm.start()]).strip() if hm else ""
        is_whole_repeal = (
            not before_b
            and (
                cur_hdr.startswith("derogado")
                or cur_hdr.startswith("suprimido")
                or cur_hdr.startswith("redaccion derogada")
            )
            and "por" in cur_hdr
            and ("anteriormente" not in cur_hdr or not live)
        )
        is_any_repeal = (cur_hdr.startswith("derogado") or cur_hdr.startswith("suprimido")) and "por" in cur_hdr
        is_mod_hdr = (
            "redaccion dada" in cur_hdr
            or "redaccion derogada" in cur_hdr
            or "agregado" in cur_hdr
            or "reincorporado" in cur_hdr
        )
        for am in re.finditer(r"<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>", line, re.I):
            tgt_norm, _ = parse_impo_href(am.group(1))
            if not tgt_norm:
                continue
            if is_any_repeal or is_mod_hdr:
                cited.add(tgt_norm)
            ym = YEAR_4_RE.search(tgt_norm)
            yr = int(ym.group(1)) if ym else None
            if yr is not None:
                if is_whole_repeal:
                    repeal_years.append(yr)
                elif is_mod_hdr:
                    mod_years.append(yr)

    # Fallback for inline repeal stubs without a `Derogado/s por:` note (e.g. Civil arts. 1960..2005)
    if not live and not repeal_years and plain_text:
        m4 = TEXT_DATE_4_RE.search(plain_text)
        if m4:
            repeal_years.append(int(m4.group(0)))
        else:
            m2 = TEXT_DATE_SHORT_RE.search(plain_text)
            if m2:
                yy = int(m2.group(1))
                repeal_years.append((1900 + yy) if yy >= 30 else (2000 + yy))

    repeal_yr = min(repeal_years) if repeal_years else None
    last_mod_yr = max(mod_years) if mod_years else None
    return repeal_yr, last_mod_yr, frozenset(cited)


def is_collapsed_amending(texto_html: str) -> bool:
    """M-13: article body is `(*)` optionally preceded by a parenthetical title `(...).-`."""
    plain = strip_html(texto_html or "").strip()
    return bool(COLLAPSED_RE.match(plain))


def extract_subs(texto_html: str) -> str:
    """M-16: informational list of line-start numeral / literal labels."""
    plain = strip_html(texto_html or "")
    labels: list[str] = []
    lines = plain.splitlines()
    romans = roman_items(lines)
    for idx, line in enumerate(lines):
        if idx in romans:
            label = romans[idx][0]
            if label not in labels:
                labels.append(label)
            continue
        m = SUB_LINE_RE.match(line)
        if m:
            tok = re.sub(r"\s+", "", m.group(1)).rstrip(").-")
            tok = re.sub(r"(?<=\d)\.?o$", "°", tok)
            if tok and tok not in labels:
                labels.append(tok)
    return " ".join(labels)


def _letter_rank(letter: str, primes: int) -> tuple[int, int]:
    return (ord(letter) - ord("A"), primes)


def split_blob_disposiciones(texto: str) -> tuple[list[tuple[str, str]], list[str]]:
    """M-05 sequential splitter for lettered provisions (`A)` .. `Z'')`).

    Normalizes acute accents (`´`) and straight double quotes (`"`) into ASCII
    primes (`'`, `''`). Only splits at line-start labels that advance the
    alphabetical / prime sequence so mid-sentence `literal A)` is never split.
    """
    provisions: list[tuple[str, str]] = []
    gaps: list[str] = []
    current_nr: str | None = None
    current_lines: list[str] = []
    last_rank: tuple[int, int] | None = None

    for line in texto.splitlines():
        m = BLOB_LETTER_RE.match(line)
        is_new = False
        if m:
            letter = m.group(1).upper()
            raw_primes = m.group(2).replace("\u00b4", "'").replace("\u2019", "'").replace('"', "''")
            primes = len(raw_primes)
            rank = _letter_rank(letter, primes)
            if last_rank is None:
                # First provision must start at A
                if rank == (0, 0):
                    is_new = True
            else:
                prev_l, prev_p = last_rank
                # Expected next: same letter with +1 prime (V -> V', Z -> Z' -> Z''),
                # OR next letter (with 0 primes), OR forward jump in letter (record gap)
                if letter == chr(ord("A") + prev_l) and primes == prev_p + 1:
                    is_new = True
                elif ord(letter) - ord("A") == prev_l + 1 and primes == 0:
                    is_new = True
                elif ord(letter) - ord("A") > prev_l + 1 and primes == 0:
                    is_new = True
                    gaps.append(f"{chr(ord('A') + prev_l)}->{letter}")

            if is_new:
                if current_nr is not None:
                    provisions.append((current_nr, "\n".join(current_lines).strip()))
                current_nr = letter + ("'" * primes)
                current_lines = [m.group(3)]
                last_rank = rank
                continue

        if current_nr is not None:
            current_lines.append(line)

    if current_nr is not None:
        provisions.append((current_nr, "\n".join(current_lines).strip()))
    return provisions, gaps


def parse_impo_bytes(norm_id: str, raw: bytes) -> ParsedNorm:
    """Parse raw IMPO JSON bytes into a `ParsedNorm`."""
    data, encoding, suspect = decode_raw_json(raw, norm_id)
    diag = ParseDiagnostics(encoding=encoding, encoding_suspect=suspect)

    unknown_top = sorted(k for k in data.keys() if k not in KNOWN_TOP_KEYS)
    diag.unknown_top_keys = unknown_top

    norm_refs_html = resolve_alias(data, TOP_ALIASES["norm_refs_html"], "norm_refs_html", norm_id)
    norm_refs_url = resolve_alias(data, TOP_ALIASES["norm_refs_url"], "norm_refs_url", norm_id)
    regulated_norm_id = extract_regulated_norm_id(norm_refs_html)

    nro, anio = infer_nro_anio(norm_id, data)
    tipo = infer_tipo(norm_id, str(data.get("tipoNorma") or ""))
    nombre = nfc(str(data.get("nombreNorma") or data.get("tipoNorma") or norm_id)).strip()
    promulgacion = normalize_date_iso(data.get("fechaPromulgacion"))
    publicacion = normalize_date_iso(data.get("fechaPublicacion"))

    articulos = data.get("articulos") or []
    unknown_art: set[str] = set()
    for a in articulos:
        for k in a.keys():
            if k not in KNOWN_ARTICLE_KEYS:
                unknown_art.add(k)
    diag.unknown_article_keys = sorted(unknown_art)

    nodes: list[ParsedNode] = []

    def add_node(**kwargs: Any) -> int:
        idx = len(nodes)
        nodes.append(ParsedNode(index=idx, **kwargs))
        return idx

    # -----------------------------------------------------------------------
    # M-05: Detect single-blob lettered norm (e.g. Disposiciones Transitorias)
    # -----------------------------------------------------------------------
    if len(articulos) == 1:
        a0 = articulos[0]
        raw_text = nfc(str(a0.get("textoArticulo") or ""))
        raw_notes = resolve_alias(a0, ARTICLE_ALIASES["notes"], "notes", norm_id)
        provisions, gaps = split_blob_disposiciones(strip_html(raw_text))
        if len(provisions) >= 2:
            diag.is_blob = True
            diag.blob_gaps = gaps
            raw_tit = re.sub(r"\s+", " ", strip_html(str(a0.get("titulosArticulo") or ""))).strip()
            root_title = raw_tit or "DISPOSICIONES"
            # Root container node holds the norm-level notes (M-05 rule 4)
            root_idx = add_node(
                kind="encabezado",
                nr="UNICO",
                parent_idx=None,
                live=True,
                subs="",
                heading_title=root_title,
                raw_text="",
                raw_notes=raw_notes,
            )
            for prov_nr, prov_text in provisions:
                add_node(
                    kind="disposicion",
                    nr=prov_nr,
                    parent_idx=root_idx,
                    live=True,
                    subs=extract_subs(prov_text),
                    raw_text=prov_text,
                    raw_notes="",
                )
            _check_duplicates(nodes, diag)
            return ParsedNorm(
                norm_id=norm_id,
                tipo=tipo,
                nro=nro,
                anio=anio,
                nombre=nombre,
                promulgacion=promulgacion,
                publicacion=publicacion,
                norm_refs_html=norm_refs_html,
                norm_refs_url=norm_refs_url,
                nodes=nodes,
                diagnostics=diag,
            )

    # -----------------------------------------------------------------------
    # Standard multi-article norm (M-03 rank-aware heading stack + M-04 ranges)
    # -----------------------------------------------------------------------
    # Pre-scan 1: learn per-norm heading ranks from multi-part `titulosArticulo`,
    # check whether the norm lacks explicit `CAPITULO` headings but has a clean
    # sequential Roman-numeral chapter series (`I - ...`, `II - ...`, `III - ...`),
    # and record bare article numbers for single-letter `secArticulo="A"` slot check.
    norm_rank = dict(DEFAULT_HEADING_RANK)
    has_explicit_capitulo = False
    roman_candidates: list[str] = []
    bare_article_nrs: set[str] = set()
    empty_bare_nrs: set[str] = set()
    nonempty_slot_nrs: set[str] = set()
    numeric_secs: dict[str, set[int]] = {}
    for a in articulos:
        a_nro = str(a.get("nroArticulo") or "").strip()
        a_sec = str(a.get("secArticulo") or "").strip()
        if a_sec.isdigit():
            numeric_secs.setdefault(a_nro, set()).add(int(a_sec))
        a_txt = strip_html(str(a.get("textoArticulo") or "")).strip()
        a_notes = strip_html(resolve_alias(a, ARTICLE_ALIASES["notes"], "notes", norm_id)).strip()
        if not a_sec:
            if a_txt or a_notes:
                bare_article_nrs.add(a_nro)
            else:
                empty_bare_nrs.add(a_nro)
        elif re.match(r"^[A-Za-z]$", a_sec) and (a_txt or a_notes):
            a_tit = re.sub(r"\s+", " ", strip_html(str(a.get("tituloArticulo") or ""))).strip()
            if re.search(rf"\b{re.escape(a_nro)}$", a_tit):
                nonempty_slot_nrs.add(a_nro)
        tit_raw = str(a.get("titulosArticulo") or "")
        parts = [p.strip() for p in re.split(r"<br\s*/?>", tit_raw, flags=re.I) if strip_html(p).strip()]
        parsed_scan = [parse_heading_part(p) for p in parts]
        for kw, _ord_nr, h_title in parsed_scan:
            if kw == "capitulo":
                has_explicit_capitulo = True
            elif kw == "encabezado":
                rm = ROMAN_CHAPTER_RE.match(h_title)
                if rm:
                    roman_candidates.append(rm.group(1).upper())
        if len(parsed_scan) >= 2:
            kinds = [x[0] for x in parsed_scan if x[0] != "encabezado"]
            for parent_k, child_k in zip(kinds, kinds[1:]):
                if parent_k != child_k and norm_rank.get(parent_k, 90) >= norm_rank.get(child_k, 90):
                    norm_rank[child_k] = norm_rank.get(parent_k, 90) + 5

    # Bare empty records superseded by a non-empty single-letter slot record with bare title
    # (e.g. Código Rural: empty `259` followed by `259_A` titled "Artículo 259").
    superseded_empty_bare: set[str] = (empty_bare_nrs - bare_article_nrs) & nonempty_slot_nrs
    bare_article_nrs |= (empty_bare_nrs - superseded_empty_bare)

    uniq_romans = list(dict.fromkeys(roman_candidates))
    infer_roman_chapters = (not has_explicit_capitulo) and len(uniq_romans) >= 3 and ("I" in uniq_romans[:2])
    url_aliases: dict[tuple[str, str], tuple[str, str]] = {}
    candidate_url_aliases: dict[tuple[str, str], tuple[str, str]] = {}

    # active_stack holds `(kind, nr, node_idx)` for genuine structural containers only
    active_stack: list[tuple[str, str, int]] = []
    # path_to_idx maps tuple of `(kind, nr)` from root down -> node_idx
    path_to_idx: dict[tuple[tuple[str, str], ...], int] = {}
    # Track dead article numbers already expanded from a repealed `secArticulo` range
    # so IMPO's overlapping repealed ranges (e.g. Comercio 1523..1781 & 1764..1785)
    # do not emit duplicate dead nodes.
    seen_range_dead: set[str] = set()

    for a in articulos:
        tit_raw = str(a.get("titulosArticulo") or "")
        parts = [p.strip() for p in re.split(r"<br\s*/?>", tit_raw, flags=re.I) if strip_html(p).strip()]
        if parts:
            parsed_parts = [parse_heading_part(p) for p in parts]
            # Log non-keyword rubrics/epigraphs (e.g. "OBJETO DE ESTE CODIGO", "1º - ...")
            # without pushing them as structural containers onto `active_stack` (M-03),
            # EXCEPT when the norm has zero explicit CAPITULO headings and uses a sequential
            # Roman series (`I - ...`, `II - ...`, e.g. Ley 11.029, Decreto-Ley 15.605).
            structural_parts: list[tuple[str, str, str]] = []
            for kw, ord_nr, h_title in parsed_parts:
                if kw == "encabezado":
                    rm = ROMAN_CHAPTER_RE.match(h_title) if infer_roman_chapters else None
                    if rm:
                        r_ord = rm.group(1).upper()
                        diag.inferred_chapters.append(h_title)
                        structural_parts.append(("capitulo", r_ord, h_title))
                    else:
                        diag.unrecognized_headings.append(h_title)
                else:
                    structural_parts.append((kw, ord_nr, h_title))
            if structural_parts:
                for kw, ord_nr, h_title in structural_parts:
                    cur_rank = norm_rank.get(kw, 90)
                    # Pop every open container of the same or lower rank (rank >= cur_rank)
                    # per part so repeated headings (e.g. `SECCION IV <br> SECCION IV` in
                    # Ley 19.149) deduplicate instead of self-nesting (M-03).
                    pop_pos = next(
                        (
                            i
                            for i, (k, _, _) in enumerate(active_stack)
                            if k == kw or norm_rank.get(k, 90) >= cur_rank
                        ),
                        None,
                    )
                    if pop_pos is not None:
                        active_stack = active_stack[:pop_pos]
                    prefix = tuple((k, n) for k, n, _ in active_stack) + ((kw, ord_nr),)
                    if prefix in path_to_idx:
                        node_idx = path_to_idx[prefix]
                    else:
                        parent_idx = active_stack[-1][2] if active_stack else None
                        node_idx = add_node(
                            kind=kw,
                            nr=ord_nr,
                            parent_idx=parent_idx,
                            live=True,
                            subs="",
                            heading_title=h_title,
                        )
                        path_to_idx[prefix] = node_idx
                    active_stack.append((kw, ord_nr, node_idx))

        parent_idx = active_stack[-1][2] if active_stack else None
        raw_nro = str(a.get("nroArticulo") or "").strip()
        raw_sec = str(a.get("secArticulo") or "").strip()
        raw_text = nfc(str(a.get("textoArticulo") or ""))
        raw_notes = resolve_alias(a, ARTICLE_ALIASES["notes"], "notes", norm_id)

        collapsed = is_collapsed_amending(raw_text)
        # M-12: Only whole-article `Derogado/s por:` / `Suprimido/s por:` marks `live = False`.
        # Partial repeals (`Inciso 1º) derogado/s por:`, `Numeral 24) derogado/s por:`,
        # `Pena de destierro suprimido/s por:`) leave the rest of the article in force.
        repealed_by_note = has_derogado_header(
            raw_notes,
            allow_prefixed=False,
            allow_prior_when_collapsed=collapsed,
        )
        plain_text = re.sub(r"\s+", " ", strip_html(raw_text)).strip()
        repealed_by_stub = bool(REPEAL_STUB_RE.match(plain_text))
        live = not (repealed_by_note or repealed_by_stub)
        repeal_year, last_mod_year, note_cited_norms = _extract_temporal_note_meta(raw_notes, plain_text, live)

        if collapsed:
            diag.collapsed_count += 1
            # `(*)` is expected for collapsed amending articles, repealed placeholders,
            # and articles whose collapsed note records a partial repeal/suppression.
            if live and not (has_mod_header(raw_notes) or has_derogado_header(raw_notes, allow_prefixed=True)):
                diag.collapsed_unexplained.append(raw_nro)

        # M-04 & M-11: IMPO uses `secArticulo` in three ways:
        # (a) numeric sec > nro -> repealed range (e.g. CC 131..144) -> expand
        # (b) single-letter slot marker (e.g. Rural 176 with secArticulo="A", tituloArticulo="Artículo 176",
        #     and no bare 176) -> canonicalize to bare "176" + record url_alias "176-A" -> "176"
        # (c) suffix (BIS, TER, QUATER, or sub-number < nro like CNA 120-1..120-8) -> single article "nro-sec"
        # (d) sub-number >= nro inside a complete `nro_1, nro_2, .., nro_sec` series (annexed regulation whose
        #     articles all hang from one decree article, e.g. Decreto 647/979 `1_1`..`1_39`) -> same as (c)
        if raw_sec:
            is_subnumber = raw_sec.isdigit() and numeric_secs.get(raw_nro, set()).issuperset(range(1, int(raw_sec) + 1))
            if raw_nro.isdigit() and raw_sec.isdigit() and int(raw_sec) > int(raw_nro) and not is_subnumber:
                start_n, end_n = int(raw_nro), int(raw_sec)
                diag.expanded_ranges.append((raw_nro, raw_sec))
                if live:
                    diag.range_not_repealed.append((raw_nro, raw_sec))
                overlap_skipped: list[int] = []
                for k in range(start_n, end_n + 1):
                    ks = str(k)
                    if not live and ks in seen_range_dead:
                        overlap_skipped.append(k)
                        continue
                    if not live:
                        seen_range_dead.add(ks)
                    add_node(
                        kind="articulo",
                        nr=ks,
                        parent_idx=parent_idx,
                        live=live,
                        subs="" if (collapsed or not live) else extract_subs(raw_text),
                        raw_text=raw_text if k == start_n else "",
                        raw_notes=raw_notes,
                        collapsed=collapsed,
                        from_range=True,
                        repealed_by_note=repealed_by_note,
                        repeal_year=repeal_year,
                        last_mod_year=last_mod_year,
                        note_cited_norms=note_cited_norms,
                        repeal_stub_text=plain_text if repealed_by_stub else "",
                    )
                if overlap_skipped:
                    diag.overlapping_ranges.append((str(min(overlap_skipped)), str(max(overlap_skipped))))
                continue
            elif re.match(r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?$", raw_sec):
                raw_tit_art = re.sub(r"\s+", " ", strip_html(str(a.get("tituloArticulo") or ""))).strip()
                suffixed_nr = normalize_article_nr(f"{raw_nro}-{raw_sec}")
                if (
                    re.match(r"^[A-Za-z]$", raw_sec)
                    and raw_nro not in bare_article_nrs
                    and re.search(rf"\b{re.escape(raw_nro)}$", raw_tit_art)
                ):
                    nr = normalize_article_nr(raw_nro)
                    url_aliases[("articulo", suffixed_nr)] = ("articulo", nr)
                else:
                    nr = suffixed_nr
                add_node(
                    kind="articulo",
                    nr=nr,
                    parent_idx=parent_idx,
                    live=live,
                    subs="" if (collapsed or not live) else extract_subs(raw_text),
                    raw_text=raw_text,
                    raw_notes=raw_notes,
                    collapsed=collapsed,
                    from_range=False,
                    repealed_by_note=repealed_by_note,
                    repeal_year=repeal_year,
                    last_mod_year=last_mod_year,
                    note_cited_norms=note_cited_norms,
                    repeal_stub_text=plain_text if repealed_by_stub else "",
                )
                continue
            else:
                diag.range_unparsed.append((raw_nro, raw_sec))

        # Skip phantom empty bare record when superseded by a non-empty slot record
        # carrying the same bare article number (e.g. Código Rural empty `259` + real `259_A`).
        if (
            not raw_sec
            and raw_nro in superseded_empty_bare
            and not plain_text
            and not strip_html(raw_notes).strip()
        ):
            continue

        nr = normalize_article_nr(raw_nro)
        if raw_sec:
            raw_url = str(a.get("urlArticulo") or "").strip()
            if raw_url:
                url_norm, url_nr = parse_impo_href(raw_url)
                if url_norm == norm_id and url_nr and url_nr != nr:
                    candidate_url_aliases.setdefault(("articulo", url_nr), ("articulo", nr))
        add_node(
            kind="articulo",
            nr=nr,
            parent_idx=parent_idx,
            live=live,
            subs="" if (collapsed or not live) else extract_subs(raw_text),
            raw_text=raw_text,
            raw_notes=raw_notes,
            collapsed=collapsed,
            from_range=False,
            repealed_by_note=repealed_by_note,
            repeal_year=repeal_year,
            last_mod_year=last_mod_year,
            note_cited_norms=note_cited_norms,
            repeal_stub_text=plain_text if repealed_by_stub else "",
        )

    key_counts = Counter((nd.kind, nd.nr) for nd in nodes)
    existing_keys = set(key_counts)
    for src_key, tgt_key in candidate_url_aliases.items():
        if src_key not in key_counts and key_counts.get(tgt_key, 0) == 1:
            url_aliases.setdefault(src_key, tgt_key)
    for src_key, tgt_key in NORM_ARTICLE_ALIASES.get(norm_id, {}).items():
        if src_key not in existing_keys and tgt_key in existing_keys:
            url_aliases[src_key] = tgt_key

    _check_duplicates(nodes, diag)
    return ParsedNorm(
        norm_id=norm_id,
        tipo=tipo,
        nro=nro,
        anio=anio,
        nombre=nombre,
        promulgacion=promulgacion,
        publicacion=publicacion,
        norm_refs_html=norm_refs_html,
        norm_refs_url=norm_refs_url,
        nodes=nodes,
        diagnostics=diag,
        url_aliases=url_aliases,
        regulated_norm_id=regulated_norm_id,
    )


def _check_duplicates(nodes: list[ParsedNode], diag: ParseDiagnostics) -> None:
    seen: set[tuple[str, str, int | None]] = set()
    for n in nodes:
        # For articles/dispositions, uniqueness is (kind, nr) across the norm (unless annexes added later)
        key = (n.kind, n.nr, None if n.kind in ("articulo", "disposicion") else n.parent_idx)
        if key in seen:
            diag.duplicate_keys.append(key)
        seen.add(key)


def load_cached_norm(cache_dir: Path, norm_id: str) -> ParsedNorm:
    gz_path = cache_dir / f"{norm_id}.json.gz"
    if gz_path.exists():
        raw = gzip.open(gz_path, "rb").read()
    else:
        raw = (cache_dir / f"{norm_id}.json").read_bytes()
    return parse_impo_bytes(norm_id, raw)
