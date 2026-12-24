#!/usr/bin/env python3
"""Reference extraction for UyLaw (MODEL.md M-06, M-14, M-15, M-18).

Strictly separates two surfaces (never merged):
  * Track A (`extract_track_a`): curated IMPO `<a href="/bases/...">` links in
    `notasArticulo`, tagged with their nearest `<b>...</b>` relation header.
  * Track B (`extract_track_b`): untagged Spanish prose citations extracted from
    `textoArticulo` (live, non-collapsed articles only; trailing `Fuente:`
    provenance credits stripped) using documented regex patterns.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from impo_common import (
    LATIN_SUFFIXES,
    ROMAN_INDEX,
    ROMAN_SEQ,
    SPANISH_ORDINALS,
    fold,
    norm_base,
    normalize_article_nr,
    parse_impo_href,
    strip_html,
)
from parse_impo import DEROGADO_HEADER_RE, YEAR_4_RE, ParsedNode, ParsedNorm, _iter_note_entries

# ---------------------------------------------------------------------------
# Track A: IMPO `notasArticulo` tagged links (M-06, M-14)
# ---------------------------------------------------------------------------

TOKEN_RE = re.compile(
    r"(<(?:b|strong)\b[^>]*>.*?</(?:b|strong)>|<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>)",
    re.S | re.I,
)


def classify_header(raw_header: str) -> str:
    """Map an IMPO bold note header to the M-14 fixed relation set."""
    h = fold(strip_html(raw_header)).rstrip(":").strip()
    if h.startswith("ver en esta norma"):
        return "verInterno"
    if h in ("ver", "ver ademas"):
        return "ver"
    if "dio nueva redaccion a" in h:
        return "modifica"
    if "agrego a" in h:
        return "agrega"
    if "redaccion dada" in h or "agregado/s por" in h or "agregado por" in h or "reincorporado" in h:
        return "modificadoPor"
    if (h.startswith("derogado") or h.startswith("suprimido")) and "por" in h:
        return "derogadoPor"
    if h.startswith("reglamentado") and "por" in h:
        return "reglamentadoPor"
    return "otro"


@dataclass(frozen=True)
class TaggedRef:
    src_idx: int
    src_nr: str
    relation: str
    raw_header: str
    target_norm_id: str
    target_kind: str  # "articulo", "seccion", "capitulo", or "" (whole norm)
    target_nr: str  # "" for whole norm
    link_text: str
    is_internal: bool
    in_scope: bool
    explicit_containers: tuple[tuple[str, str], ...] = ()


@dataclass
class TrackAResult:
    internal_ver: list[TaggedRef] = field(default_factory=list)
    external_ver: list[TaggedRef] = field(default_factory=list)
    external_out_of_scope: list[TaggedRef] = field(default_factory=list)
    mod_refs: list[TaggedRef] = field(default_factory=list)
    other_refs: list[TaggedRef] = field(default_factory=list)
    header_histogram: dict[str, int] = field(default_factory=dict)
    ver_interno_anomalies: list[TaggedRef] = field(default_factory=list)


def extract_track_a(
    norm: ParsedNorm,
    in_scope_bases: set[str],
    in_scope_norms: set[str] | None = None,
) -> TrackAResult:
    """Walk `notasArticulo` of every node in `norm` and classify all `/bases/` links."""
    res = TrackAResult()
    extra_norms = in_scope_norms or set()
    own_articles = {nd.nr for nd in norm.nodes if nd.kind == "articulo"}
    for node in norm.nodes:
        if not node.raw_notes:
            continue
        current_raw_hdr = ""
        current_rel = "otro"
        for m in TOKEN_RE.finditer(node.raw_notes):
            tok = m.group(1)
            if tok.lower().startswith(("<b", "<strong")):
                current_raw_hdr = re.sub(r"\s+", " ", strip_html(tok)).strip()
                current_rel = classify_header(current_raw_hdr)
                res.header_histogram[current_raw_hdr] = res.header_histogram.get(current_raw_hdr, 0) + 1
                continue
            href = m.group(2)
            link_text = re.sub(r"\s+", " ", strip_html(m.group(3))).strip()
            tgt_norm, tgt_nr = parse_impo_href(href)
            if tgt_norm is None:
                continue
            is_internal = tgt_norm == norm.norm_id
            in_scope = is_internal or (norm_base(tgt_norm) in in_scope_bases) or (tgt_norm in extra_norms)

            # IMPO has no per-division URL path, so links to Secciones/Capítulos use
            # `?busqueda=...` (giving tgt_nr == "") with the division label(s) in link_text.
            targets: list[tuple[str, str]]
            if tgt_nr:
                # Mirror M-04: IMPO hrefs like `/1523_1781` normalize to `1523-1781` where lo < hi
                # refers to an expanded repealed range (not a sub-article like `120-6` where 6 < 120).
                # A label that is itself an article of this norm (`1-5` in Decreto 647/979) is not a range.
                rm_href = None if (is_internal and tgt_nr in own_articles) else re.match(r"^(\d+)-(\d+)$", tgt_nr)
                if rm_href and int(rm_href.group(1)) < int(rm_href.group(2)) and (int(rm_href.group(2)) - int(rm_href.group(1))) <= 300:
                    targets = [("articulo", str(k)) for k in range(int(rm_href.group(1)), int(rm_href.group(2)) + 1)]
                else:
                    targets = [("articulo", tgt_nr)]
            else:
                dm = SIMPLE_DIV_RE.search(link_text)
                if dm:
                    div_kind = _norm_div_kind(dm.group(1))
                    targets = [(div_kind, r) for r in _expand_ordinal_list(dm.group(2))]
                else:
                    targets = [("", "")]

            for tgt_kind, resolved_nr in targets:
                ref = TaggedRef(
                    src_idx=node.index,
                    src_nr=node.nr,
                    relation=current_rel,
                    raw_header=current_raw_hdr,
                    target_norm_id=tgt_norm,
                    target_kind=tgt_kind,
                    target_nr=resolved_nr,
                    link_text=link_text,
                    is_internal=is_internal,
                    in_scope=in_scope,
                )
                if current_rel == "verInterno" and not is_internal:
                    res.ver_interno_anomalies.append(ref)

                if current_rel in ("modifica", "agrega", "modificadoPor", "derogadoPor", "reglamentadoPor"):
                    res.mod_refs.append(ref)
                elif current_rel in ("verInterno", "ver"):
                    if is_internal:
                        res.internal_ver.append(ref)
                    elif in_scope:
                        res.external_ver.append(ref)
                    else:
                        res.external_out_of_scope.append(ref)
                else:
                    res.other_refs.append(ref)
    return res


# ---------------------------------------------------------------------------
# Track B: Spanish prose citations in `textoArticulo` (M-15)
# ---------------------------------------------------------------------------

# Strip TOCAF-style historical source credits ("Fuente: ley 15.903 de ...") before Track B
FUENTE_CREDIT_RE = re.compile(r"\bFuentes?(?:/s)?\s*:\s*.*$", re.I)

# Strip verbatim substituted replacement bodies embedded inside historical amending articles
# (e.g. "quedan sustituidas por las siguientes: LIBRO IV ...", "redactados de la siguiente forma: \"Artículo 79. ...")
EMBEDDED_REPLACEMENT_RE = re.compile(
    r"(?:\b(?:por\s+(?:el|los|la|las)\s+siguientes?|redactad[oa]s?\s+de\s+la\s+siguiente\s+(?:forma|manera)|redactad[oa]s?\s+en\s+la\s+siguiente\s+forma(?=\s*:\s*\"ART[IÍ]CULO\s+\d+)|con\s+la\s+siguiente\s+redacci[oó]n)\s*:\s*).*$",
    re.I,
)
AMENDING_COLLAPSED_LEAD_RE = re.compile(
    r"^\s*(?:\([^)]+\)\s*[\.\-]*\s*)?(?:Sustit[uú]y[ea]nse?|Modif[íi]qu[ea]nse?|Agr[eé]g[au]ese|Incorp[oó]r[ea]se|D[eé]se\s+nueva\s+redacci[oó]n)\b.*:\s*\(\*\)\s*$",
    re.I,
)

# Article number token:
#   168, 168°, 1.732 (thousands-separated, 1.000..2.999), 14-BIS, 8° bis,
#   132.1 (1-2 digit decimal sub-article or paragraph; never 5-digit law numbers like 18.874),
#   279 B (uppercase letter suffix only, excluding Spanish conjunctions Y/E/O,
#   law shorthand "L. 15.903" / "L 14.800", and budget table marks "X 042")
ART_NUM_TOKEN = (
    r"(?:[12]\.\d{3}(?!\d)[º°ª]?"
    r"|\d+(?!\.\d{3})(?:\.\d{1,2}(?!\d)|(?:[º°ª]|o\.(?=\s*(?:,|y\b|e\b|de\b)))?(?:[\s\-]*(?:" + "|".join(LATIN_SUFFIXES) + r")"
    r"|(?-i:\s+(?![YEO]\b)(?!L\.?\s*\d)(?!X\s+\d{3})[A-Z])(?=\s|,|\.|;|\)|$))?))"
)

# List separator accepting ", y", ", e", ", o", ",", "y", "e", "o", "a", "al"
LIST_SEP_RE = r"(?:,\s*(?:y|e|o)\s+|\s*,\s*|\s+(?:y|e|o|a|al)\s+)"

PROSE_ART_RE = re.compile(
    r"\b(?:art[íi]culos?\s+|arts?\.\s*)"
    r"("
    + ART_NUM_TOKEN
    + r"(?:"
    + LIST_SEP_RE
    + ART_NUM_TOKEN
    + r")*)",
    re.I,
)

# Relative citations (kept separate from faults per M-15):
PROSE_RELATIVE_RE = re.compile(
    r"\b(?:(?:art[íi]culos?\s+|arts?\.\s*)(?:anterior(?:es)?|siguiente(?:s)?|precedente(?:s)?)"
    r"|presente\s+art[íi]culo"
    r"|este\s+art[íi]culo"
    r"|dicho\s+art[íi]culo)\b",
    re.I,
)

# Division keywords & ordinals for both Track A `?busqueda=` links and Track B chains.
# Put full Spanish ordinal words BEFORE Roman `[IVXLCDM]+` and anchor with `\b` so
# `C` (Roman 100) never matches the leading letter of `Cuarto` or `Capítulo`.
DIV_ORD_TOKEN = (
    r"(?:PRIMER[OA]|SEGUND[OA]|TERCER[OA]|CUART[OA]|QUINT[OA]|SEXT[OA]|S[EÉ]PTIM[OA]"
    r"|OCTAV[OA]|NOVEN[OA]|D[EÉ]CIM[OA]|[UÚ]NIC[OA]|PRELIMINAR|[IVXLCDM]+|\d+)\b"
)
DIV_ORD_LIST = DIV_ORD_TOKEN + r"(?:(?:,\s*(?:y|e)\s+|\s*,\s*|\s+(?:y|e|a)\s+)" + DIV_ORD_TOKEN + r")*"

SIMPLE_DIV_RE = re.compile(
    r"\b(secci[oó]n(?:es)?|secc\.|cap[íi]tulos?|caps?\.)\s*(" + DIV_ORD_LIST + r")",
    re.I,
)

# Hierarchical division chains (parsed as ONE unit so parent containers are not double-counted):
#  * Top-down:  "Libro I, Título VI, Capítulo VII, Sección VI"
#  * Bottom-up: "Sección I del Capítulo II del Título V [del Libro I]"
#  * Simple:    "Secciones VIII, IX, X, XI y XVI", "Capítulo II"
_DIV_KW_ALL = r"(?:libros?|t[íi]tulos?|cap[íi]tulos?|caps?\.|(?<!sub-)(?<!sub)secci[oó]n(?:es)?|secc\.)"
_DIV_LINK = r"(?:\s*\"[^\"]{1,100}\"\s*(?:,\s*)?(?:del|de\s+la)\s+|\s*,\s*(?:del|de\s+la)\s+|\s*(?:,|\bdel\b|\bde\s+la\b)\s+|\s+)"
DIV_CHAIN_RE = re.compile(
    r"\b("
    + _DIV_KW_ALL
    + r"\s*"
    + DIV_ORD_LIST
    + r"(?:"
    + _DIV_LINK
    + _DIV_KW_ALL
    + r"\s*"
    + DIV_ORD_LIST
    + r")*)",
    re.I,
)
_DIV_SEG_RE = re.compile(r"\b(" + _DIV_KW_ALL + r")\s*(" + DIV_ORD_LIST + r")", re.I)

DIV_RANK = {"libro": 1, "titulo": 2, "capitulo": 3, "seccion": 4}

# Explicit self-qualifiers after a citation (take precedence over any leading external norm!)
SELF_QUAL_RE = re.compile(
    r"^\s*(?:,\s*)?(?:y\s+siguientes\s+)?(?:de\s+est[ea]|del\s+presente|de\s+la\s+presente)\s+"
    r"(?:c[oó]digo|ley|t[íi]tulo|libro|cap[íi]tulo|secci[oó]n|decreto[\s\-]+ley)\b",
    re.I,
)

# Optional qualifiers sitting between an article number and its external norm name:
_QUAL_PREFIX = (
    r"^\s*(?:\s*(?:"
    r"[º°ª]"
    r"|o\.(?=\s)"
    r"|\.(?=\s+(?:del?|de\s+la)\s+)"
    r"|\)(?=\s+(?:del?|de\s+la)\s+)"
    r"|\"[^\"]{1,120}\""
    r"|-\s*[^-\n]{2,80}\s*-"
    r"|\([^)]{1,60}\)"
    r"|(?:,\s*)?(?:inclusive|en\s+lo\s+pertinente|en\s+su\s+caso|(?:y\s+)?siguientes(?:\s+y\s+concordantes)?|(?:y\s+)?concordantes(?:\s+y\s+complementari[oa]s)?|\"in\s+fine\"|in\s+fine)"
    r"|(?:,\s*)?(?:incisos?|inc\.|numeral(?:es)?|num\.|literal(?:es)?|lit\.|apartados?|p[aá]rrafos?|ordinal(?:es)?)\s+[0-9A-Za-zÁÉÍÓÚÑº°ª\)\.,\s\-yoe\"]{1,80}?"
    r"|(?:,\s*)?(?:(?:del|de\s+la)\s+)?(?:Libro|T[íi]tulo|Cap[íi]tulo|Secci[oó]n)\s+[0-9A-Za-zÁÉÍÓÚÑ\s\-]{1,35}?"
    r"|(?:,\s*(?:y|e)\s+|,\s*|\b(?:y|e)\s+)\d+(?:[º°ª]|[\s\-]*(?:" + "|".join(LATIN_SUFFIXES) + r"))?"
    r"))*\s*,?\s*"
)

# "del presente Decreto" / "de este Decreto" after a citation inside a decree, also past sub-unit qualifiers
# ("art. 62 literal a del presente decreto")
SELF_DECREE_QUAL_RE = re.compile(
    _QUAL_PREFIX + r"(?:de\s+est[ea]|del\s+presente|de\s+la\s+presente)\s+(?:decreto|reglamentaci[oó]n|reglamento)\b(?![\s\-]+ley)",
    re.I,
)

EXT_CONST_RE = re.compile(
    _QUAL_PREFIX + r"de\s+la\s+(?:presente\s+)?Constituci[oó]n(?:\s+de\s+la\s+Rep[uú]blica)?\b",
    re.I,
)

_KNOWN_CODE_PATTERNS = [
    r"C[oó]digo\s+Aduanero\s+de\s+la\s+Rep[uú]blica\s+Oriental\s+del\s+Uruguay",
    r"C[oó]digo\s+de\s+lo\s+Contencioso\s+Administrativo",
    r"C[oó]digo\s+de\s+la\s+Ni[ñn]ez\s+y\s+(?:de\s+)?la\s+Adolescencia",
    r"C[oó]digo\s+General\s+del?\s+Proceso",
    r"C[oó]digo\s+del\s+Proceso\s+Penal",
    r"C[oó]digo\s+de\s+Procedimiento(?:\s+Civil)?",
    r"C[oó]digo\s+de\s+Organizaci[oó]n\s+de\s+los\s+Tribunales",
    r"C[oó]digo\s+de\s+Instrucci[oó]n\s+Criminal",
    r"C[oó]digo\s+de\s+Comercio",
    r"C[oó]digo\s+de\s+Miner[íi]a",
    r"C[oó]digo\s+de\s+Aguas",
    r"C[oó]digo\s+Tributario",
    r"C[oó]digo\s+Aeron[aá]utico",
    r"C[oó]digo\s+Aduanero",
    r"C[oó]digo\s+Civil",
    r"C[oó]digo\s+Penal",
    r"C[oó]digo\s+Rural",
    r"Texto\s+Ordenado\s+de\s+(?:la\s+)?Contabilidad\s+y\s+Administraci[oó]n\s+Financiera\s+del\s+Estado",
    r"Texto\s+Ordenan?do(?:\s+\d{4})?",
    r"TOCAF",
    r"C\.?A\.?R\.?O\.?U\.?",
    r"C\.?G\.?P\.?",
]

EXT_CODE_RE = re.compile(
    _QUAL_PREFIX
    + r"(?:(?:del?\s+)?(?:"
    + "|".join(_KNOWN_CODE_PATTERNS)
    + r")\b|del\s+(?:C[oó]digo\s+(?:del?\s+)?[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,40}?)(?=[.,;()\n]|\s+(?:y|o|e|que|en|para|por|con|sin|cuando|si|al|del|de\s+la|o\s+en|\()\b|\s*\(|$))",
    re.I,
)
_LAW_PREFIX = (
    r"(?:(?:llamad[oa]|denominad[oa])\s+)?"
    r"Ley\s+"
    r"(?:(?:Especial|Fundamental|Org[aá]nica(?:\s+(?:Militar|Municipal|Policial))?|Constitucional|General|Nacional|Marco|Electoral|Forestal|Presupuestal)\s*,?\s*)?"
    r"(?:de\s+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,80}?\s+)?"
    r"(?:(?:N[º°o\.]*|n[uú]mero)\s*)?"
)

EXT_LAW_RE = re.compile(
    _QUAL_PREFIX + r"(?:(?:de\s+(?:(?:la|a)\s+)?|del\s+la\s+))?(" + _LAW_PREFIX + r"\d[\d\.]*)\b"
    r"|" + _QUAL_PREFIX + r"(?:del?\s+)?(Decreto[\s\-]+Ley\s+(?:(?:N[º°o\.]*|n[uú]mero)\s*)?\d[\d\.]*)\b"
    r"|" + _QUAL_PREFIX + r"(?:del|de)\s+(Decreto\s+(?:(?:del\s+Poder\s+Ejecutivo|Departamental|reglamentario)\s+)?(?:(?:N[º°o\.]*|n[uú]mero)\s*)?\d[\d\./]*)\b",
    re.I,
)
EXT_TREATY_RE = re.compile(
    _QUAL_PREFIX
    + r"(?:del\s+(?:llamado\s+)?(?:Tratado|Convenio|Pacto|Protocolo|Estatuto|Reglamento|Acuerdo|Acto\s+Institucional|Proyecto(?:\s+de\s+Ley)?|Presupuesto\s+(?:de\s+Sueldos\s+y\s+Gastos|General)|Texto\s+Legal\s+Ordenado|Est[aá]ndar\s+Internacional|\"?R[eé]gimen\s+de\b|(?:Decreto[\s\-]+Ley|Decreto(?:\s+del\s+Poder\s+Ejecutivo)?)\s+de\s+\d+)\b"
    + r"|de\s+los\s+Contratos?\s+de\s+Pr[eé]stamos?\b"
    + r"|de\s+las\s+(?:modificaciones\s+presupuestales|leyes\s+(?:N[º°o\.]*\s*)?\d[\d\.]*\s+y\s+\d[\d\.]*)\b"
    + r"|de\s+la\s+(?:Coordinaci[oó]n\s+de\s+Leyes|Ley\s+General\s+de\s+Sueldos|Convenci[oó]n|Carta|Declaraci[oó]n|Acordada|Ley\s+Org[aá]nica|Ley\s+Presupuestal\s+de\s+esta\s+fecha|Ley\s+de\s+[A-ZÁÉÍÓÚÑa-záéíóúñ0-9]+|llamad[oa]\s+\"?Ley\s+Especial\"?)\b)",
    re.I,
)
# Coordinated external citation later in the same semicolon-delimited clause:
# e.g. "artículo 32 y en los apartados 1 y 2 del artículo 34 del Código Tributario"
# or   "artículos 1523 a 1781, inclusive, ... y el artículo 670 del Código de Comercio;"
# or   "abuso sexual (artículo 272 BIS), ... y corrupción (artículo 274) del Código Penal"
# or   "artículo 214 y numeral 2) del artículo 298 de la Constitución"
COORD_EXT_CODE_RE = re.compile(
    r"^\s*(?:[º°ª]\s*)?(?:\)\s*)?(?:\"[^\"]{1,100}\"\s*)?(?:\([^)]{1,60}\)\s*)?(?:-\s*[^-\n]{2,80}\s*-\s*)?(?:,\s*)?"
    r"(?:inclusive\s*,?\s*)?(?:antigua\s+numeraci[oó]n\s*,?\s*)?(?:y|e|o|,|\()\s*(?:[^.;]|(?<=\bArt)\.|(?<=\bArts)\.|(?<=\bN)\.|(?<=\bNo)\.|(?<=\bNro)\.|(?<=\d)\.(?=\d)){0,700}?\b(?:"
    + r"del?\s+("
    + "|".join(_KNOWN_CODE_PATTERNS)
    + r")|de\s+(?:la\s+)?(" + _LAW_PREFIX + r"\d[\d\.]*)"
    + r"|del?\s+(Decreto[\s\-]+Ley\s+(?:(?:N[º°o\.]*|n[uú]mero)\s*)?\d[\d\.]*)"
    + r"|del?\s+(Decreto\s+(?:(?:N[º°o\.]*|n[uú]mero)\s*)?\d[\d\./]*)"
    + r"|de\s+la\s+(?:presente\s+)?(Constituci[oó]n(?:\s+de\s+la\s+Rep[uú]blica)?))\b",
    re.I,
)
# Semicolon-separated list of pure citation fragments ending in a trailing external norm
# before the sentence-ending period (e.g. Ley 16.170 art. 267:
# "inciso primero del artículo 18; artículo 19; literal B) del artículo 24; ... y artículo 36 de la Ley Nº 15.939").
SEMI_LIST_EXT_RE = re.compile(
    r"^\s*(?:[º°ª]\s*)?(?:\)\s*)?;\s*[^.]{0,450}?\b(?:"
    + r"del?\s+("
    + "|".join(_KNOWN_CODE_PATTERNS)
    + r")|de\s+(?:la\s+)?(" + _LAW_PREFIX + r"\d[\d\.]*)"
    + r"|del\s+(Decreto[\s\-]+Ley\s+(?:(?:N[º°o\.]*|n[uú]mero)\s*)?\d[\d\.]*)"
    + r"|de\s+la\s+(?:presente\s+)?(Constituci[oó]n(?:\s+de\s+la\s+Rep[uú]blica)?))\b",
    re.I,
)
_SEMI_FRAG_ONLY_RE = re.compile(
    r"^(?:(?:y|e|o)\s+)?"
    r"(?:(?:el|la|los|las|al|del|de\s+la|en\s+el|en\s+la|en\s+los|en\s+las)\s+)?"
    r"(?:(?:incisos?|inc\.|numeral(?:es)?|num\.|literal(?:es)?|lit\.|apartados?|p[aá]rrafos?|ordinal(?:es)?|art[íi]culos?|arts?\.|cap[íi]tulos?|secci[oó]n(?:es)?|t[íi]tulos?|libros?|primero|segundo|tercero|cuarto|quinto|sexto|s[eé]ptimo|octavo|noveno|d[eé]cimo|[uú]ltimo|final|del?|de\s+la|de\s+los|de\s+las|y|e|o|a|al|bis|ter|quater|quinquies|[0-9]+[º°ª]?|[A-Za-z]\)|[,.\(\)\s\-])+)$",
    re.I,
)
REGULATED_TITLE_RE = re.compile(
    _QUAL_PREFIX + r"del?\s+t[íi]tulo\s+(?:que\s+se\s+reglament[ae]|reglamentado)\b",
    re.I,
)
REGULATED_NORM_RE = re.compile(
    _QUAL_PREFIX
    + r"(?:"
    + r"(?:de\s+)?(?:la\s+)?(?:ley|norma)\s+(?:que\s+se\s+reglament[ae]|reglamentada)"
    + r"|del?\s+(?:decreto[\s\-]+ley|c[oó]digo)\s+(?:que\s+se\s+reglament[ae]|reglamentado)"
    + r"|que\s+se\s+reglament[ae]"
    + r")\b",
    re.I,
)
DECREE_BARE_LAW_RE = re.compile(
    _QUAL_PREFIX + r"de\s+la\s+ley\b(?![\s\-]*(?:N[º°o\.]*|n[uú]mero|\d|de\s+[A-ZÁÉÍÓÚÑ]|citad|referid|mencionad|precitad|aludid))",
    re.I,
)
_ANAPH_MOD = r"(?:citad[oa]|precitad[oa]|referid[oa]|mencionad[oa]|expresad[oa]|dich[oa]|mism[oa]|aludid[oa])"
EXT_ANAPHORIC_RE = re.compile(
    _QUAL_PREFIX
    + r"(?:"
    + r"de\s+(?:la\s+misma(?:\s+norma|\s+ley)?|la\s+" + _ANAPH_MOD + r"\s+(?:ley|norma)|la\s+(?:ley|norma)\s+" + _ANAPH_MOD + r"|la\s+(?:primera|segunda)\s+ley\s+citada|dicha\s+(?:ley|norma)|esa\s+ley|aqu[eé]lla\s+ley|su\s+ley\s+org[aá]nica|la\s+ley\s+respectiva|la\s+ley\s+que\s+lo\s+cre[oó]|las\s+referidas\s+disposiciones)"
    + r"|del?\s+(?:mismo|" + _ANAPH_MOD + r"\s+(?:c[oó]digo|cuerpo|decreto[\s\-]+ley|decreto|acto|t[íi]tulo|texto\s+legal|reglamento)|(?:c[oó]digo|cuerpo|decreto[\s\-]+ley|decreto|acto|t[íi]tulo|reglamento)\s+" + _ANAPH_MOD + r")"
    + r"|(?:precedentemente\s+)?citad[oa]s?\b|precitad[oa]s?\b|referid[oa]s?\b|mencionad[oa]s?\b|de\s+referencia\b|en\s+[eé]l\s+determinad[oa]s?\b"
    + r")",
    re.I,
)
PRE_POSSESSIVE_RE = re.compile(
    r"\b(?:de\s+su|en\s+su|por\s+su|conforme\s+a\s+su)\s+$|\bpor\s+la\s+misma\s+normativa\s*\($",
    re.I,
)

# Leading external norm name appearing BEFORE the citation within the same clause:
#   "Código General del Proceso (artículos 346 y 347)"
#   "Código Penal artículos 277 BIS, 280 a 280 QUINQUIES"
#   "normas del Código Rural relativas a animales invasores (artículos 39 a 48)"
#   "Ley Nº 15.903, de 10 de noviembre de 1987, artículo 450"
LEADING_NORM_RE = re.compile(
    r"\b("
    + "|".join(_KNOWN_CODE_PATTERNS)
    + r"|Constituci[oó]n(?:\s+de\s+la\s+Rep[uú]blica)?"
    + r"|" + _LAW_PREFIX + r"\d[\d\.]*"
    + r"|Decreto[\s\-]+Ley\s+(?:N[º°o\.]*\s*)?\d[\d\.]*"
    + r"|Decreto\s+(?:N[º°o\.]*\s*)?\d[\d\./]*"
    + r")\b",
    re.I,
)

# Second-chance reading of an explicit trailing norm whose spelling EXT_*_RE does not accept
# ("artículo 89 de la Ley Nª 17.296", "artículo 285 la Ley N° 16.736", "artículo 237- Ley 17.930",
# "artículo 48 y ss. del decreto 640/978"). Applied only when every strict rule has failed.
_LOOSE_ABBR_RE = re.compile(
    r"\b(?:n[º°ª]?|nos?|nros?|arts?|inc|incs|num|lit|ss|sigs?|sgtes?|dec|ro|do|to)$", re.I
)
_LOOSE_CODE_ABBR = [
    (r"\bC\.\s*Civil\b", "Código Civil"),
    (r"\bC\.\s*C\.(?=\s|\)|$)", "Código Civil"),
    (r"\bC\.\s*Penal\b", "Código Penal"),
]
# Decretos-leyes "especiales" (1983) have their own number series: never look them up as Decreto-Ley N.
_LOOSE_SPECIAL_DL_RE = re.compile(_QUAL_PREFIX + r"(?:del?\s+)?Decreto-Ley\s+Especial\b", re.I)
# Títulos of the Texto Ordenado (tax code compilation), which is not in the corpus.
_LOOSE_TO_RE = re.compile(
    r"^\s*[,\-(]?\s*(?:(?:del?\s+)?(?:T[íi]tulo|TOT)\s+(?:N\S*\s*)?[0-9IVX]+\s*,?\s*(?:del?\s+)?)?(?:Texto\s+Ordenado|T\.\s*O\b)", re.I
)
_LOOSE_TITULO_RE = re.compile(r"^\s*,?\s*del\s+T[íi]tulo\s+(?:\d{1,2}|[IVX]{1,6})\b", re.I)
_LOOSE_LIBRO_RE = re.compile(r"^\s*,?\s*del\s+Libro\s+[IVX]{1,4}\s*[-–—]\s*Del\s+Procedimiento\b", re.I)
_LOOSE_NAMED_LAW_RE = re.compile(
    r"^\s*,?\s*de\s+la\s+ley\s+[A-Za-zÁÉÍÓÚÑáéíóúñ\s]{3,40}?\s+(?:n[uú]mero|N°)\s*(\d[\d\.]*)", re.I
)
_LOOSE_OTHER_RE = re.compile(
    _QUAL_PREFIX + r"(?:de\s+la\s+Resoluci[oó]n\b|del\s+Decreto-Ley\s+del?\s+\d{1,2}\s+de\b|del?\s+llamado\s+Acto\s+Institucional\b)", re.I
)


def _clause_after_loose(text: str, pos: int) -> str:
    """Like `_clause_after`, but keeps periods of `ss.`, `Nro.`, `Dec.`, `C. Civil` and old ordinals (`9.o`, `5.°`)."""
    window = text[pos : pos + 480]
    for m in re.finditer(r"[.;]", window):
        i = m.start()
        if m.group(0) == ";":
            return window[:i]
        prev, nxt = window[:i], window[i + 1 : i + 3]
        prev_char = prev[-1:] if prev else (text[pos - 1] if pos > 0 else "")
        if prev == "o" and pos and text[pos - 1].isdigit() and re.match(r"\s+Ley\b", window[i + 1:], re.I):
            continue
        if prev_char.isdigit() and re.match(r"\d|[º°ª]|o\b", nxt):
            continue
        if _LOOSE_ABBR_RE.search(prev) or re.search(r"(?<![A-Za-zÁÉÍÓÚÑ])[A-Z]$", prev):
            continue
        return window[:i]
    return window


def _normalize_loose(after: str) -> str:
    """Rewrite the spelling variants seen in IMPO texts into the form the strict rules accept."""
    t = re.sub(r"^\.(?:[º°ª]|o\b)", "°", after)
    t = re.sub(r"^(?:ro|do|to)\.?(?=\s)", "°", t, flags=re.I)
    t = re.sub(r"^\s*(?:y|e)\s+(?:ss|sigs?|sgtes?)\b\.?", "", t, flags=re.I)
    t = re.sub(r"(?<=\d)\.(?:[º°ª]|o\b)", "°", t)
    t = re.sub(r"\bN(?:ª|ro\.?|\.\s*[º°ªo])(?=\s*\d)", "N° ", t, flags=re.I)
    t = re.sub(r"\bde\s+(?:al|le\s+la)\s+ley\b", "de la ley", t, flags=re.I)
    t = re.sub(r"\bde\s+la\s+ley\s*-\s*(?=\d)", "de la ley ", t, flags=re.I)
    t = re.sub(r"\bLey\s+N[º°]\s+Ley\s+(?=\d)", "Ley N° ", t, flags=re.I)
    t = re.sub(r"\bLey(?=\d)", "Ley ", t, flags=re.I)
    t = re.sub(r"\b(?:Decreto|Dec\.?)\s*-?\s*Ley\b", "Decreto-Ley", t, flags=re.I)
    for pat, full in _LOOSE_CODE_ABBR:
        t = re.sub(pat, full, t)
    # Missing preposition: "artículo 285 la Ley", "artículo 32 decreto 151/03", "art. 91 el Código", "(artículo 237- Ley"
    t = re.sub(r"^\s*[-,]?\s*(?:de\s+)?(?:la\s+)?(?:nombrada\s+)?(?=Ley\s+(?:N[º°]\s*)?\d)", " de la ", t, flags=re.I)
    t = re.sub(r"^\s*(?:de\s+la\s+)nombrada\s+(?=Ley\b)", " de la ", t, flags=re.I)
    t = re.sub(r"^\s*[-,]?\s*(?:el\s+)?(?=(?:Decreto(?:-Ley)?\s+(?:N[º°]\s*)?\d|C[oó]digo\s+[A-Z]))", " del ", t, flags=re.I)
    return t


NAMED_CODES: dict[str, str] = {
    "codigo civil": "codigo-civil/16603-1994",
    "codigo penal": "codigo-penal/9155-1933",
    "codigo general del proceso": "codigo-general-proceso/15982-1988",
    "codigo general de proceso": "codigo-general-proceso/15982-1988",
    "codigo del proceso penal": "codigo-proceso-penal-2017/19293-2014",
    "codigo tributario": "codigo-tributario/14306-1974",
    "codigo de comercio": "codigo-comercio/817-1865",
    "codigo de la ninez y la adolescencia": "codigo-ninez-adolescencia/17823-2004",
    "codigo de la ninez y de la adolescencia": "codigo-ninez-adolescencia/17823-2004",
    "codigo aduanero": "codigo-aduanero/19276-2014",
    "codigo aduanero de la republica oriental del uruguay": "codigo-aduanero/19276-2014",
    "codigo rural": "codigo-rural/10024-1941",
    "codigo de aguas": "codigo-aguas/14859-1978",
    "codigo de mineria": "codigo-mineria/15242-1982",
    "codigo aeronautico": "codigo-aeronautico/14305-1974",
    "codigo de lo contencioso administrativo": "codigo-contencioso-administrativo/20333-2024",
    "texto ordenado de la contabilidad y administracion financiera del estado": "tocaf2012/150-2012",
    "texto ordenado de contabilidad y administracion financiera del estado": "tocaf2012/150-2012",
    "tocaf": "tocaf2012/150-2012",
    "carou": "codigo-aduanero/19276-2014",
    "c.a.r.o.u.": "codigo-aduanero/19276-2014",
    "c.a.r.o.u": "codigo-aduanero/19276-2014",
    "cgp": "codigo-general-proceso/15982-1988",
    "c.g.p.": "codigo-general-proceso/15982-1988",
    "c.g.p": "codigo-general-proceso/15982-1988",
    "constitucion": "constitucion/1967-1967",
    "constitucion de la republica": "constitucion/1967-1967",
}


@dataclass(frozen=True)
class ProseRef:
    src_idx: int
    src_nr: str
    target_norm_id: str  # canonical NormId if resolved, or raw external name
    target_kind: str  # "articulo", "seccion", "capitulo", or ""
    target_nr: str
    snippet: str
    is_internal: bool
    in_scope: bool
    explicit_containers: tuple[tuple[str, str], ...] = ()
    # Binding rule when traced ("default_internal", "list_header", "enum_item_header", ...); not part of identity
    rule: str = field(default="", compare=False)

    @property
    def container_path(self) -> str:
        return "/".join(f"{kind}:{nr}" for kind, nr in self.explicit_containers)


@dataclass
class TrackBResult:
    internal_refs: list[ProseRef] = field(default_factory=list)
    external_refs: list[ProseRef] = field(default_factory=list)
    external_out_of_scope: list[ProseRef] = field(default_factory=list)
    relative_mentions: list[tuple[int, str, str]] = field(default_factory=list)
    # Headings of, and citations to, articles that IMPO gives only as text inside one article (M-15)
    embedded_mentions: list[tuple[int, str, str]] = field(default_factory=list)
    # Citations to `N` resolved to the only existing variant `N-k` (M-15): (src_nr, target norm, N, N-k)
    suffix_aliased: list[tuple[str, str, str, str]] = field(default_factory=list)


def _norm_div_kind(raw_kw: str) -> str:
    k = fold(raw_kw).rstrip(".")
    if k.startswith("libr"):
        return "libro"
    if k.startswith("titul"):
        return "titulo"
    if k.startswith("cap"):
        return "capitulo"
    return "seccion"


def _expand_ordinal_list(expr: str) -> list[str]:
    chunks = re.split(r"(?:,\s*(?:y|e)\b|\s*,\s*|\s+\b(?:y|e)\b\s+)", expr.strip(), flags=re.I)
    out: list[str] = []
    for c in chunks:
        tok = fold(c).upper().strip()
        if not tok:
            continue
        rm = re.match(r"^([A-Z0-9]+)\s+(?:A|AL)\s+([A-Z0-9]+)$", tok)
        if rm:
            a = SPANISH_ORDINALS.get(rm.group(1), rm.group(1))
            b = SPANISH_ORDINALS.get(rm.group(2), rm.group(2))
            if a in ROMAN_INDEX and b in ROMAN_INDEX and ROMAN_INDEX[a] <= ROMAN_INDEX[b]:
                out.extend(ROMAN_SEQ[ROMAN_INDEX[a] : ROMAN_INDEX[b] + 1])
                continue
        out.append(SPANISH_ORDINALS.get(tok, tok))
    return out


def _expand_article_list(expr: str) -> list[str]:
    """Expand lists & ranges including decimal ('132.1 a 132.4') and Latin suffix ('280 a 280 QUINQUIES')."""
    chunks = re.split(r"(?:,\s*(?:y|e|o)\b|\s*,\s*|\s+\b(?:y|e|o)\b\s+)", expr.strip(), flags=re.I)
    out: list[str] = []
    for ch in chunks:
        ch = re.sub(r"(?<=\d)o\.|[º°ª]", "", ch, flags=re.I).strip()
        if not ch:
            continue
        # Normalize thousands-separated article numbers ("1.732" -> "1732", "2.370" -> "2370")
        ch = re.sub(r"\b([12])\.(\d{3})\b", r"\1\2", ch)
        # 1. Integer range: "256 a 261" or "1523 a 1781"
        rm = re.match(r"^(\d+)\s+(?:a|al)\s+(\d+)$", ch, flags=re.I)
        if rm:
            lo, hi = int(rm.group(1)), int(rm.group(2))
            if lo <= hi and (hi - lo) <= 300:
                out.extend(str(k) for k in range(lo, hi + 1))
                continue
        # 2. Decimal range: "132.1 a 132.4" or "203.1 a 203.3" or "132.1 a 134.2"
        drm = re.match(r"^(\d+)\.(\d+)\s+(?:a|al)\s+(\d+)\.(\d+)$", ch, flags=re.I)
        if drm:
            a1, s1, a2, s2 = int(drm.group(1)), int(drm.group(2)), int(drm.group(3)), int(drm.group(4))
            if a1 == a2 and s1 <= s2 and (s2 - s1) <= 50:
                out.extend(f"{a1}.{k}" for k in range(s1, s2 + 1))
                continue
            if a1 < a2 and (a2 - a1) <= 200:
                out.extend(str(k) for k in range(a1, a2 + 1))
                continue
        # 3. Latin suffix range: "280 a 280 QUINQUIES" -> 280, 280-BIS, ..., 280-QUINQUIES
        lrm = re.match(
            r"^(\d+)\s+(?:a|al)\s+(\d+)[\s\-]+(" + "|".join(LATIN_SUFFIXES) + r")$",
            ch,
            flags=re.I,
        )
        if lrm and lrm.group(1) == lrm.group(2):
            base = lrm.group(1)
            end_suf = lrm.group(3).upper()
            if end_suf == "CUATER":
                end_suf = "QUATER"
            seq = ["BIS", "TER", "QUATER", "QUINQUIES", "SEXIES", "SEPTIES", "OCTIES", "NONIES", "DECIES"]
            if end_suf in seq:
                out.append(base)
                for suf in seq[: seq.index(end_suf) + 1]:
                    out.append(f"{base}-{suf}")
                continue
        # 4. Single dotted article/paragraph: "132.1" or "338.2" (resolved against target norm later)
        if re.match(r"^\d+\.\d+$", ch):
            out.append(ch)
            continue
        # 5. Uppercase single-letter suffix: "279 B" -> "279-B"
        lm = re.match(r"^(\d+)\s+([A-Z])$", ch)
        if lm:
            out.append(f"{lm.group(1)}-{lm.group(2)}")
            continue
        out.append(normalize_article_nr(ch))
    return out


def _clause_after(text: str, pos: int, *, stop_at_semicolon: bool = True) -> str:
    """Slice from `pos` up to the end of the current sentence/clause (`.`, `;`, or 480 chars).

    Preserves a single trailing dot right after a letter suffix (`279 B. del Código Penal`)
    and dots inside law numbers (`Ley N° 18.437`).
    """
    window = text[pos : pos + (480 if stop_at_semicolon else 600)]
    pat = r"[.;]" if stop_at_semicolon else r"\."
    for m in re.finditer(pat, window):
        if m.group(0) == ";":
            return window[: m.start()]
        idx = m.start()
        # Keep period in "279 B. del Código Penal"
        if idx == 0 and re.match(r"^\.\s+(?:del?|de\s+la)\s+", window, re.I):
            continue
        # Keep period inside numbers like "18.437", dotted acronyms ("C.A.R.O.U."), or abbreviations ("N°.", "Art.")
        if idx > 0 and idx + 1 < len(window) and window[idx - 1].isdigit() and window[idx + 1].isdigit():
            continue
        if idx > 0 and window[idx - 1].isupper() and (
            (idx + 1 < len(window) and window[idx + 1].isupper())
            or (idx >= 2 and window[idx - 2] == ".")
        ):
            continue
        if idx > 0 and re.search(r"\b(?:n[º°]?|nos?|arts?|inc|num|lit|ap)$", window[:idx], re.I):
            continue
        return window[:idx]
    return window


def _clause_before(text: str, pos: int) -> str:
    """Slice backward from `pos` to the start of the current sentence (up to 420 chars).

    Avoids stopping at periods inside abbreviations (`Art.`, `Nº.`, `10.783`, `1.o`).
    """
    start = max(0, pos - 420)
    window = text[start:pos]
    # Find last semicolon or sentence-ending period (period followed by space + uppercase, not after short abbr)
    last_break = -1
    for m in re.finditer(r";|(?<![A-Z0-9])\.(?=\s+[A-ZÁÉÍÓÚÑ])", window):
        before_dot = window[: m.start()]
        if re.search(r"\b(?:arts?|n|nos?|cap|secc|inc|num|lit|dr|sr)$", before_dot, re.I):
            continue
        last_break = m.end()
    return window[last_break:] if last_break >= 0 else window


_LAW_NUM_PARSE_RE = re.compile(
    r"^(?:(?:llamad[oa]|denominad[oa])\s+)?(Ley|Decreto[\s\-]+Ley)\s+"
    r"(?:(?:Especial|Fundamental|Org[aá]nica(?:\s+(?:Militar|Municipal|Policial))?|Constitucional|General|Nacional|Marco|Electoral|Forestal|Presupuestal)\s*,?\s*)?"
    r"(?:de\s+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,80}?\s+)?"
    r"(?:(?:N[º°o\.]*|n[uú]mero)\s*)?(\d[\d\.]*)$",
    re.I,
)
_DECREE_NUM_PARSE_RE = re.compile(
    r"^Decreto\s+(?:(?:del\s+Poder\s+Ejecutivo|Departamental|reglamentario)\s+)?(?:(?:N[º°o\.]*|n[uú]mero)\s+)?(\d+)\s*/\s*(\d{2,4})$",
    re.I,
)


def _lookup_norm_name(
    raw_name: str,
    host_norm_id: str,
    in_scope_bases: set[str],
    extra_norms: set[str],
    law_index: dict[str, str] | None = None,
) -> tuple[str, bool, bool]:
    folded = fold(raw_name)
    norm_id = NAMED_CODES.get(folded)
    if norm_id:
        in_sc = (norm_base(norm_id) in in_scope_bases) or (norm_id in extra_norms)
        return norm_id, norm_id == host_norm_id, in_sc
    if law_index:
        dm = _DECREE_NUM_PARSE_RE.match(raw_name.strip())
        if dm:
            d_num, d_yr = int(dm.group(1)), dm.group(2)
            resolved = law_index.get(f"decreto:{d_num}-{d_yr}")
            if resolved:
                in_sc = (norm_base(resolved) in in_scope_bases) or (resolved in extra_norms)
                return resolved, resolved == host_norm_id, in_sc
        lm = _LAW_NUM_PARSE_RE.match(raw_name.strip())
        if lm:
            kind_raw, num_raw = lm.group(1), lm.group(2)
            num_clean = re.sub(r"[^\d]", "", num_raw)
            if num_clean:
                tipo = "decreto-ley" if "decreto" in kind_raw.lower() else "ley"
                resolved = law_index.get(f"{tipo}:{int(num_clean)}") or law_index.get(f"any:{int(num_clean)}")
                if resolved:
                    in_sc = (norm_base(resolved) in in_scope_bases) or (resolved in extra_norms)
                    return resolved, resolved == host_norm_id, in_sc
    return raw_name, False, False


# Consolidated versions modelled in the corpus whose earlier versions are not: a citation written
# before the consolidation year refers to an earlier text (TOCAF 1991/1996, Constitución 1934/1942,
# Código Rural 1875), so it must not bind to the modelled consolidation.
_YEAR_GAP = (
    r"\s*(?:\(\s*T\.?O\.?C\.?A\.?F\.?\s*\)\s*)?,?\s*"
    r"(?:(?:de(?:l\s+a[ñn]o)?|aprobad[oa]\s+en(?:\s+el\s+a[ñn]o)?|vigente\s+en)\s+|\(\s*)?"
)
_HISTORICAL_TARGETS: dict[str, tuple[int, str, re.Pattern[str], tuple[re.Pattern[str], ...]]] = {
    "tocaf2012/150-2012": (
        2012,
        "tocaf",
        re.compile(
            r"\b(?:T\.?O\.?C\.?A\.?F\.?|Texto\s+Ordenado\s+de\s+(?:la\s+)?Contabilidad(?:\s+y\s+Administraci[oó]n\s+Financiera)?"
            r"(?:\s+del\s+Estado)?)",
            re.I,
        ),
        (re.compile(r"^\s*(?:\(\s*T\.?O\.?C\.?A\.?F\.?\s*\)\s*)?,?\s*(?:aprobado\s+por\s+(?:el\s+)?)?Decreto\s+(?:N[º°o\.]*\s*)?150/0?12\b", re.I),),
    ),
    "constitucion/1967-1967": (
        1967,
        "constitucion",
        re.compile(r"\bConstituci[oó]n(?:\s+de\s+la\s+Rep[uú]blica(?:\s+Oriental\s+del\s+Uruguay)?)?", re.I),
        (),
    ),
    "codigo-rural/10024-1941": (
        1941,
        "codigo-rural",
        re.compile(r"\bC[oó]digo\s+Rural", re.I),
        (),
    ),
}


def _explicit_target_year(
    name_re: re.Pattern[str],
    extra_2012: tuple[re.Pattern[str], ...],
    text: str,
    *,
    last: bool,
) -> int | None:
    """Year written right after the one mention of the target that this citation is bound to.

    Only the mention attached to the citation counts (the first one after it, or the last one before
    it for a leading norm), and only a year that directly qualifies that mention: "TOCAF 2012",
    "TOCAF de 2012", "Constitución de la República de 1942", "Constitución (1967)". Years elsewhere in
    the clause belong to other expressions and are ignored.
    """
    hits = list(name_re.finditer(text))
    if not hits:
        return None
    mh = hits[-1] if last else hits[0]
    tail = text[mh.end() : mh.end() + 80]
    my = re.match(_YEAR_GAP + r"((?:1[89]|20)\d{2})\b", tail, re.I)
    if my:
        return int(my.group(1))
    if any(rx.match(tail) for rx in extra_2012):
        return 2012
    return None


def _apply_historical_guard(
    resolved: tuple[str, bool, bool],
    after_clause: str,
    src_years: tuple[int, int] | None,
    *,
    before_clause: str = "",
    leading: bool = False,
) -> tuple[str, bool, bool]:
    """Keep citations to earlier versions of TOCAF, the Constitution and the Código Rural out of the
    modelled consolidations (P1 in docs/PLAN_CIERRE_CORPUS.md).

    Order of evidence, per citation:
      1. the year written on the mention bound to this citation ("TOCAF de 2012" = "TOCAF 2012");
      2. otherwise the year range `src_years` = `(lo, hi)` of the version of the citing text that
         holds this citation (see `citation_year_range`): `hi` below the consolidation year means
         an earlier version (`<x>-historical`); `lo` at or after it binds; a range straddling it
         means the applicable version is unknown and the citation is kept out of scope as
         `<x>-version-uncertain` instead of guessing.
    Out-of-scope markers preserve the citation rather than dropping it or misbinding it.
    """
    tgt, is_internal, _in_sc = resolved
    if is_internal or tgt not in _HISTORICAL_TARGETS:
        return resolved
    consolidated, label, name_re, extra_2012 = _HISTORICAL_TARGETS[tgt]
    text = before_clause if leading else after_clause
    year = _explicit_target_year(name_re, extra_2012, text, last=leading)
    if year is not None:
        return resolved if year >= consolidated else (f"{label}-historical", False, False)
    if not src_years:
        return resolved
    lo, hi = src_years
    if hi < consolidated:
        return f"{label}-historical", False, False
    if lo >= consolidated:
        return resolved
    return f"{label}-version-uncertain", False, False


_NOTE_SUB_PREFIX_RE = re.compile(
    r"^\s*(numerales?|numeral|incisos?|literales?|literal|apartados?|ordinales?|p[aá]rrafos?)\s+(.*)$",
    re.I | re.S,
)
_INLINE_NUMERAL_RE = re.compile(r"(?:^|(?<=[\s;:.]))(\d{1,3})\s*(?:[º°]|o(?=[\s).]))?\s*[).\-–—]?\s+(?=[A-ZÁÉÍÓÚÑ¿«\"])")
_INLINE_LITERAL_RE = re.compile(r"(?:^|(?<=[\s;:.]))([A-Za-z])\s*\)\s+")


def _note_mod_entries(raw_notes: str) -> list[tuple[str, str, int]]:
    """`(unit_kind, labels, year)` for each "Redacción dada / Agregado / Reincorporado por" note entry.

    `unit_kind` is "" for a whole-article change, else numeral/inciso/literal/other with the raw label
    text of the top-level unit named before the header ("Numeral 24, literal G)" -> numeral "24").
    """
    out: list[tuple[str, str, int]] = []
    for line in _iter_note_entries(raw_notes or ""):
        hm = DEROGADO_HEADER_RE.search(line)
        if not hm:
            continue
        hdr = fold(strip_html(hm.group(1))).rstrip(":").strip()
        if not (
            "redaccion dada" in hdr or "redaccion derogada" in hdr or "agregado" in hdr or "reincorporado" in hdr
        ):
            continue
        years = []
        for am in re.finditer(r"<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>", line, re.I):
            tgt_norm, _ = parse_impo_href(am.group(1))
            ym = YEAR_4_RE.search(tgt_norm or "")
            if ym:
                years.append(int(ym.group(1)))
        if not years:
            continue
        prefix = re.sub(r"\s+", " ", strip_html(line[: hm.start()])).strip()
        if not prefix:
            out.append(("", "", max(years)))
            continue
        mp = _NOTE_SUB_PREFIX_RE.match(prefix)
        if not mp:
            out.append(("other", prefix, max(years)))
            continue
        k = fold(mp.group(1))
        kind = "numeral" if k.startswith(("numer", "ordinal")) else "inciso" if k.startswith("incis") else (
            "literal" if k.startswith("liter") else "other"
        )
        # Top-level unit only: stop at the first lower unit ("Numeral 24, literal G)")
        top = re.split(r",?\s+(?:literal|inciso|numeral|apartado)", mp.group(2), maxsplit=1, flags=re.I)[0]
        out.append((kind, top, max(years)))
    return out


def _labels_in(kind: str, text: str) -> set[str]:
    if kind == "literal":
        return {m.group(1).upper() for m in re.finditer(r"\b([A-Za-z])\s*\)", text)}
    return {str(int(m.group(1))) for m in re.finditer(r"\b(\d{1,3})\b", text)}


def citation_year_range(norm: ParsedNorm, node: ParsedNode, plain: str, pos: int) -> tuple[int, int] | None:
    """Range `(lo, hi)` of the year of the version of the citing text that holds `plain[pos]`.

    The year of a citation is the year its sentence was written: the norm's own year unless a note
    re-worded the whole article, or re-worded the numeral/literal that contains the citation. A
    partial change to another numeral or literal does not move it (Ley 9.515 art. 35: numeral 24
    re-worded in 2019, the Constitution cited in numeral 4 is still the 1934 one). When a partial
    change names a unit this text cannot locate (incisos are not recoverable from collapsed text),
    the range is widened to that change's year so callers keep the uncertainty.
    """
    base = int(norm.anio or 0)
    if not base:
        return None
    entries = _note_mod_entries(node.raw_notes or "")
    if not entries:
        y = max(base, node.last_mod_year or 0)
        return (y, y)
    lo = base
    hi = base
    head = plain[:pos]
    cur_num = None
    for mm in _INLINE_NUMERAL_RE.finditer(head):
        cur_num = str(int(mm.group(1)))
    cur_lit = None
    for ml in _INLINE_LITERAL_RE.finditer(head):
        cur_lit = ml.group(1).upper()
    for kind, labels, year in entries:
        if kind == "":
            lo = max(lo, year)
            hi = max(hi, year)
        elif kind == "numeral" and cur_num is not None:
            if cur_num in _labels_in("numeral", labels):
                lo = max(lo, year)
                hi = max(hi, year)
        elif kind == "literal" and cur_lit is not None:
            if cur_lit in _labels_in("literal", labels):
                lo = max(lo, year)
                hi = max(hi, year)
        else:
            hi = max(hi, year)
    return (lo, max(lo, hi))


def _resolve_binding(
    host_norm_id: str,
    before_clause: str,
    after_clause: str,
    in_scope_bases: set[str],
    in_scope_norms: set[str] | None = None,
    law_index: dict[str, str] | None = None,
    list_header_norm: tuple[str, bool, bool] | None = None,
    regulated_norm_id: str | None = None,
    after_sentence: str | None = None,
    after_loose: str | None = None,
    host_has_titles: bool = True,
    src_effective_year: int | None = None,
    src_years: tuple[int, int] | None = None,
    trace: list[str] | None = None,
) -> tuple[str, bool, bool]:
    """Decide `(target_norm_id, is_internal, in_scope)` for a prose citation.

    `trace`, when given, receives "default_internal" if no rule named a norm and the citation fell
    back to the host norm (step 9), so callers can tell an explicit self-reference from a default.
    """
    extra_norms = in_scope_norms or set()

    def _in_scope(nid: str) -> bool:
        return (norm_base(nid) in in_scope_bases) or (nid in extra_norms)

    years = src_years if src_years is not None else (
        (src_effective_year, src_effective_year) if src_effective_year else None
    )

    def _guard(res: tuple[str, bool, bool], leading: bool = False) -> tuple[str, bool, bool]:
        return _apply_historical_guard(res, after_clause, years, before_clause=before_clause, leading=leading)

    # 1. Explicit self-qualifier after citation ("de este Código", "de esta Ley", "de este Título")
    if SELF_QUAL_RE.match(after_clause):
        return host_norm_id, True, True
    if host_norm_id.startswith("decretos/") and SELF_DECREE_QUAL_RE.match(after_clause):
        return host_norm_id, True, True

    # Exceptions belong to the decree being repealed, not its later amending decree.
    excepted = re.search(
        r"\bDecretos?\s+(?:N[º°o.]*\s*)?(\d+/\d{3,4}),?\s+de\s+\d+[º°]? de [a-záéíóú]+ de \d{4}"
        r",?\s+con excepci[oó]n de los?\s+$", before_clause, re.I,
    )
    if excepted and re.match(r"^\s*en la redacci[oó]n dada por el Decreto\b", after_clause, re.I):
        return _lookup_norm_name("Decreto " + excepted[1], host_norm_id, in_scope_bases, extra_norms, law_index)
    if re.match(r"^\s*de la Ordenanza\s+(?:N[º°o.]*\s*)?\d", after_clause, re.I):
        return "<ordenanza>", False, False
    # In editorial repeal notices the ordinal '3o.' can terminate the strict clause.
    editorial = re.match(r"^\s*(?:o\.)?\s*(Ley\s+(?:N[º°o.]*\s*)?\d[\d.]*\d)\b", after_loose or after_clause, re.I)
    if editorial and re.search(r"\bderogad[oa]\s+por\s+$", before_clause, re.I):
        return _lookup_norm_name(editorial[1], host_norm_id, in_scope_bases, extra_norms, law_index)

    # 2. Explicit trailing "de la Constitución"
    if EXT_CONST_RE.match(after_clause):
        tgt = "constitucion/1967-1967"
        return _guard((tgt, tgt == host_norm_id, _in_scope(tgt)))

    # Historic inline references such as "artículo 688, ap. 2 C.C.".
    if re.match(r"^\s*,?\s*ap\.\s*\d+[º°]?\s+C\.C\.(?![A-Za-z])", after_clause, re.I):
        tgt = "codigo-civil/16603-1994"
        return tgt, tgt == host_norm_id, _in_scope(tgt)
    # A numbered title in a dated Texto Ordenado is not a chapter of the host.
    if re.match(r"^(?:\s*,\s*(?:Secci[oó]n|Cap[íi]tulo)\s+[\dIVX]+)*\s*,\s*T[íi]tulo\s+\d+\s+del\s+T\.O\.\s*\d{4}\b", after_clause, re.I):
        return "<external_instrument>", False, False

    # A decree identified solely by date has no safe numeric binding.
    if re.match(r"^\s*del decreto del \d{1,2}[º°]? de [a-záéíóú]+ de \d{4}\b", after_clause, re.I):
        return "<external_instrument>", False, False
    if re.match(r"^\s*de Sociedades An[oó]nimas\b", after_clause, re.I):
        return "<external_instrument>", False, False
    if re.search(r"\bReglamento que se modifica, los actuales $", before_clause, re.I):
        return "<external_instrument>", False, False
    # A named code introducing a parenthesis owns the first list when a
    # subsequent, independently labelled article names a different code.
    code = re.search(r"\b(C[oó]digo [a-záéíóú]+) relativas? a [^(),;]{1,60} \($", before_clause, re.I)
    if code and fold(code[1]) in NAMED_CODES and re.match(r"^\s+y el art[íi]culo ", after_clause, re.I):
        return _guard(_lookup_norm_name(code[1], host_norm_id, in_scope_bases, extra_norms, law_index), leading=True)

    # 3. Explicit trailing "del Código ..." / ", Código ..." / "del Texto Ordenado" / "del TOCAF"
    mc = EXT_CODE_RE.match(after_clause)
    if mc:
        matched = mc.group(0)
        dm = re.search(
            r"(?:\bdel?\s+|,\s*)("
            + "|".join(_KNOWN_CODE_PATTERNS)
            + r"|C[oó]digo\s+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,40})$",
            matched,
            flags=re.I,
        )
        code_name = re.sub(r"\s+", " ", dm.group(1) if dm else matched).strip()
        return _guard(_lookup_norm_name(code_name, host_norm_id, in_scope_bases, extra_norms, law_index))

    # Resolve a backward law reference before considering coordinated later citations.
    # Require one explicit numbered law and no competing instrument in this clause.
    law_backref = re.match(
        r"^\s*(?:\.o|[º°])?\s*,?\s*de\s+la\s+(?:misma|mencionada|citada|referida)\s+"
        r"(ley\b(?:\s+(?:(?:N[º°ªo.]*|n[uú]mero)\s*)?\d[\d.]*)?)", after_clause, re.I,
    )
    if law_backref:
        if law_backref[1].lower() != "ley":
            return _lookup_norm_name(law_backref[1].replace("ª", "º"), host_norm_id, in_scope_bases, extra_norms, law_index)
        mentions = list(LEADING_NORM_RE.finditer(before_clause))
        if len(mentions) == 1 and re.match(r"ley\s+(?:N[º°o.]*\s*)?\d", mentions[0][1], re.I):
            other = before_clause[:mentions[0].start()] + " " + before_clause[mentions[0].end():]
            if not re.search(r"\b(?:ley(?:es)?|decreto|c[oó]digo|constituci[oó]n)\b", other, re.I):
                return _lookup_norm_name(mentions[0][1], host_norm_id, in_scope_bases, extra_norms, law_index)
        return "<anaphoric>", False, False

    # 3b. "del Título que se reglamenta" / "de la Ley que se reglamenta" take priority over
    #     later coordinated norms in the same clause (e.g. Decreto 150/007 art. 129).
    if REGULATED_TITLE_RE.match(after_clause):
        return "<regulated_title>", False, False
    if REGULATED_NORM_RE.match(after_clause):
        if regulated_norm_id:
            return regulated_norm_id, regulated_norm_id == host_norm_id, _in_scope(regulated_norm_id)
        return "<anaphoric>", False, False

    # "Ley X (inciso F) del artículo 4 y su sustitutivo, artículo 48 de
    # la Ley Y)" gives the second citation its own owner. Never borrow Y for 4.
    if re.match(r"^\s*y\s+su\s+sustitutivo,\s*art[íi]culo\b", after_clause, re.I):
        lead, opening, inside = before_clause.rpartition("(")
        if opening and not re.search(r"\bart[íi]culos?\b", inside, re.I):
            mentions = list(LEADING_NORM_RE.finditer(lead))
            if len(mentions) == 1:
                return _guard(_lookup_norm_name(mentions[0][1], host_norm_id, in_scope_bases, extra_norms, law_index), leading=True)
        return "<anaphoric>", False, False

    # 4. Coordinated trailing external code, law, or Constitution in the same semicolon-delimited clause,
    #    provided no finite verb, new noun-phrase citation, unclosed parenthetical, self-reference,
    #    or immediate leading external norm right before this citation intervenes.
    has_direct_leading = False
    _lm_pre = list(LEADING_NORM_RE.finditer(before_clause))
    if _lm_pre:
        _btw = before_clause[_lm_pre[-1].end() :]
        if len(_btw) <= 45 and re.match(
            r"^\s*(?:,?\s*de\s+\d{1,2}[º°]?\s+de\s+[a-záéíóú]+\s+de\s+\d{4})?\s*,?\s*$",
            _btw,
            re.I,
        ):
            has_direct_leading = True

    mcc = COORD_EXT_CODE_RE.match(after_clause)
    if mcc:
        grp_idx = next(i for i in (1, 2, 3, 4, 5) if mcc.group(i))
        prefix_part = after_clause[: mcc.start(grp_idx)]
        # If an explicit leading norm directly precedes this citation ("Ley 13.241, de ..., artículo 71 a 78")
        # and the trailing norm attaches to a *second* citation ("y artículo 11 de la ley 13.319"), do not steal it.
        if has_direct_leading and re.search(r"\b(?:art[íi]culos?|arts?\.)\b", prefix_part, re.I):
            mcc = None
    if mcc:
        grp_idx = next(i for i in (1, 2, 3, 4, 5) if mcc.group(i))
        prefix_part = after_clause[: mcc.start(grp_idx)]
        has_break = (
            prefix_part.count("(") > prefix_part.count(")")
            or bool(
                re.search(
                    r"\b(?:este\s+c[oó]digo|esta\s+ley|presente\s+(?:ley|c[oó]digo)|definid[oa]s?\s+en|previst[oa]s?\s+en|en\s+la\s+redacci[oó]n\s+dada\s+por|ser[áa]n?|deber[áa]n?|podr[áa]n?|regir[áa]n?|aplicar[áa]n?|tendr[áa]n?|corresponde|establec[ei]|dispon[ei])\b",
                    prefix_part,
                    re.I,
                )
            )
        )
        if not has_break:
            raw_tgt = mcc.group(grp_idx)
            code_name = re.sub(r"\s+", " ", raw_tgt).strip()
            return _guard(_lookup_norm_name(code_name, host_norm_id, in_scope_bases, extra_norms, law_index))

    # 5. Explicit trailing "de la Ley Nº ..." / "del Decreto-Ley Nº ..." / "del Decreto ..."
    ml = EXT_LAW_RE.match(after_clause)
    if ml:
        law_name = re.sub(r"\s+", " ", (ml.group(1) or ml.group(2) or ml.group(3))).strip()
        return _guard(_lookup_norm_name(law_name, host_norm_id, in_scope_bases, extra_norms, law_index))

    # 5b. Explicit external treaties / conventions / regulations / named organic or dated laws
    if EXT_TREATY_RE.match(after_clause):
        return "<external_instrument>", False, False

    # 5c. "del Título que se reglamenta" (e.g. DGI Texto Ordenado Título 4/7 in tax decrees) -> external
    if REGULATED_TITLE_RE.match(after_clause):
        return "<regulated_title>", False, False

    # 5d. "de la Ley que se reglamenta" / "del Código que se reglamenta" in regulatory decrees:
    #     resolve directly via IMPO's `Reglamentario/a de:` norm link when unique, else anaphoric.
    if REGULATED_NORM_RE.match(after_clause):
        if regulated_norm_id:
            return regulated_norm_id, regulated_norm_id == host_norm_id, _in_scope(regulated_norm_id)
        return "<anaphoric>", False, False

    # 5e. Bare "de la Ley" inside a Decree: a decree is never a law, so "de la Ley" refers
    #     to its regulated law (when unique in IMPO metadata) or an external anaphoric law.
    if host_norm_id.startswith("decretos/") and DECREE_BARE_LAW_RE.match(after_clause):
        if regulated_norm_id:
            return regulated_norm_id, False, _in_scope(regulated_norm_id)
        return "<anaphoric>", False, False

    # 5f. Leading "Carta Orgánica de ..." or "(SOLAS)" earlier in the same clause (external instrument)
    if (
        re.search(r"\bCarta\s+Org[aá]nica\s+de\b|\(SOLAS\)", before_clause, re.I)
        and not re.search(r"\b(?:este\s+c[oó]digo|esta\s+ley|presente\s+ley)\b", before_clause, re.I)
    ):
        return "<external_instrument>", False, False

    # 6. Anaphoric external citation ("de la misma", "del mismo", "de la ley precitada", "del referido Título", etc.)
    if EXT_ANAPHORIC_RE.match(after_clause) or PRE_POSSESSIVE_RE.search(before_clause[-40:]):
        return "<anaphoric>", False, False

    # 6b. Semicolon-separated list of pure citation fragments ending in a trailing external norm
    #     (e.g. Ley 16.170 art. 267: "artículo 18; artículo 19; literal B) del artículo 24; ... de la Ley Nº 15.939").
    if after_sentence and len(after_sentence) > len(after_clause):
        msl = SEMI_LIST_EXT_RE.match(after_sentence)
        if msl:
            grp_idx = next(i for i in (1, 2, 3, 4) if msl.group(i))
            prefix_part = after_sentence[: msl.start(grp_idx)]
            segs = [s.strip() for s in prefix_part.split(";") if s.strip()]
            # Drop the trailing preposition ("de la", "del", "de") right before the norm name
            if segs:
                segs[-1] = re.sub(r"\s+(?:de\s+la|del?|de\s+los)\s*$", "", segs[-1], flags=re.I).strip()
            if segs and all(_SEMI_FRAG_ONLY_RE.match(s) for s in segs):
                raw_tgt = msl.group(grp_idx)
                code_name = re.sub(r"\s+", " ", raw_tgt).strip()
                return _guard(_lookup_norm_name(code_name, host_norm_id, in_scope_bases, extra_norms, law_index))

    # 6c. Explicit trailing norm with a spelling the strict rules above do not accept
    if after_loose is not None and not SELF_QUAL_RE.match(after_loose):
        t = _normalize_loose(after_loose)
        if (
            _LOOSE_SPECIAL_DL_RE.match(t)
            or _LOOSE_TO_RE.match(t)
            or _LOOSE_OTHER_RE.match(t)
            or _LOOSE_LIBRO_RE.match(t)
            or EXT_TREATY_RE.match(t)
            or (not host_has_titles and _LOOSE_TITULO_RE.match(t))
        ):
            return "<external_instrument>", False, False
        if re.match(r"^\s*de\s+ese\s+texto\b", t, re.I):
            return "<anaphoric>", False, False
        if EXT_CONST_RE.match(t):
            tgt = "constitucion/1967-1967"
            return _guard((tgt, tgt == host_norm_id, _in_scope(tgt)))
        mc = EXT_CODE_RE.match(t)
        dm = re.search(r"(" + "|".join(_KNOWN_CODE_PATTERNS) + r")$", mc.group(0), re.I) if mc else None
        if dm:
            return _guard(
                _lookup_norm_name(
                    re.sub(r"\s+", " ", dm.group(1)), host_norm_id, in_scope_bases, extra_norms, law_index
                )
            )
        ml = EXT_LAW_RE.match(t)
        raw = (ml.group(1) or ml.group(2) or ml.group(3)) if ml else None
        if raw is None:
            mn = _LOOSE_NAMED_LAW_RE.match(t)
            raw = f"Ley {mn.group(1)}" if mn else None
        if raw is not None:
            return _guard(
                _lookup_norm_name(
                    re.sub(r"\s+", " ", raw).strip(), host_norm_id, in_scope_bases, extra_norms, law_index
                )
            )

    # 7. Leading external norm name earlier in the same clause:
    #    e.g. "Código General del Proceso (artículos 346 y 347)",
    #         "Código Penal artículos 277 BIS, ... violación (artículo 272), abuso sexual (artículo 272 BIS)",
    #         "normas del Código Rural relativas a animales invasores (artículos 39 a 48)",
    #         "Ley Nº 15.903 de 10/nov/987, artículo 450",
    #         "16.736, de 5 de enero de 1996, art. 694"
    m_dated_law = re.search(
        r"\b(\d{1,2}\.\d{3})\s*,?\s*de\s+\d{1,2}[º°]?\s+de\s+[a-záéíóú]+\s+de\s+\d{4}\s*\)?\s*(?:,|\()\s*$",
        before_clause,
        re.I,
    )
    if m_dated_law:
        return _guard(
            _lookup_norm_name(f"Ley {m_dated_law.group(1)}", host_norm_id, in_scope_bases, extra_norms, law_index)
        )
    # List of law numbers directly before article citations: "leyes números 2.910, artículo 18; 3.057, artículos 6º y 9º"
    m_semi_law = re.search(r"(?:^|;\s*|\bley(?:es)?\s+n[uú]meros?\s+)(\d{1,2}\.\d{3})\s*,\s*$", before_clause, re.I)
    if m_semi_law:
        return _guard(
            _lookup_norm_name(f"Ley {m_semi_law.group(1)}", host_norm_id, in_scope_bases, extra_norms, law_index)
        )

    leading_matches = list(LEADING_NORM_RE.finditer(before_clause))
    if leading_matches:
        lm = leading_matches[-1]
        between = before_clause[lm.end() :]
        has_self = bool(re.search(r"\b(?:este\s+c[oó]digo|esta\s+ley|presente\s+(?:ley|c[oó]digo))\b", between, re.I))
        is_direct = len(between) <= 45 and not re.search(
            r"\b(?:ser[áa]|deber[áa]|podr[áa]|regir[áa]|tendr[áa]|corresponde)\b", between, re.I
        )
        is_paren = "(" in between and ")" not in between and len(between) <= 100
        # Norm and citation inside the same parenthetical: "(Ley 18.315 Título III, ..., Artículos 92 a 111)"
        prefix_before_lm = before_clause[: lm.start()]
        is_same_paren = (
            prefix_before_lm.count("(") > prefix_before_lm.count(")")
            and ")" not in between
            and len(between) <= 140
            and not re.search(
                r"\b(?:ser[áa]|deber[áa]|podr[áa]|regir[áa]|tendr[áa]|corresponde)\b", between, re.I
            )
        )
        # Exception list directly following an external law (e.g. "Ley Nº 16.906, de ..., con excepción de los artículos ... y los Capítulos VI")
        is_exception_list = len(between) <= 130 and bool(
            re.search(r"\bcon\s+excepci[oó]n\s+de\b", between, re.I)
        )
        # Parenthetical list item inside a long enumeration headed by an external Code
        # (e.g. "delitos previstos en el Código Penal artículos 277 BIS, ... abuso sexual (artículo 272 BIS)")
        is_crime_list = (
            between.rstrip().endswith("(")
            and len(between) <= 800
            and bool(re.search(r"\bdelitos?\s+previstos?\s+en\s+el\s+$", before_clause[: lm.start()], re.I))
        )
        # "las normas de la ley 15.809, de ..., que establecen tributos, ... (artículos 625, 627 ...)"
        is_norms_of_law = (
            between.rstrip().endswith("(")
            and len(between) <= 260
            and bool(re.search(r"\b(?:normas|disposiciones)\s+de\s+la\s+$", before_clause[: lm.start()], re.I))
        )
        # "Ley N° 18.719, de 27 de diciembre de 2010: becarios (artículo 51), contratos artísticos (artículo 52)"
        is_colon_list = between.rstrip().endswith("(") and bool(
            re.match(r"^(?:\s*,?\s*de\s+\d{1,2}[º°]?\s+de\s+[a-z]+\s+de\s+\d{4})?\s*:", between, re.I)
        )
        if not has_self and (
            is_direct or is_paren or is_same_paren or is_exception_list or is_crime_list or is_norms_of_law or is_colon_list
        ):
            lead_name = re.sub(r"\s+", " ", lm.group(1)).strip()
            return _guard(
                _lookup_norm_name(lead_name, host_norm_id, in_scope_bases, extra_norms, law_index), leading=True
            )

    # 7b. Colon-introduced enumeration headed by a single external norm in the article's lead-in sentence
    #     (e.g. Ley 19.438 art. 6: "Abátense las asignaciones ... en la Ley N° 19.355 ... con destino a: 1) ... artículo 693")
    if list_header_norm is not None:
        if trace is not None:
            trace.append("list_header")
        return _guard(list_header_norm, leading=True)

    # 8. Bare citation inside Disposiciones Transitorias -> parent Constitution
    if host_norm_id == "disposiciones-transitorias-especiales-constitucion/1967-1967":
        tgt = "constitucion/1967-1967"
        return tgt, False, _in_scope(tgt)

    # 9. Default: internal to host norm
    if trace is not None:
        trace.append("default_internal")
    return host_norm_id, True, True


def _parse_division_chain(chain_text: str) -> list[tuple[str, str, tuple[tuple[str, str], ...]]]:
    """Parse a division chain into `(target_kind, target_nr, explicit_containers)` triples.

    Respects explicit Spanish `del`/`de la` nesting (`Capítulo II de la Sección IX`
    -> target `capitulo II` inside `seccion IX`) as well as standard hierarchy rank
    for comma-separated chains (`Libro I, Título VI, Capítulo VII, Sección VI`).
    """
    segs = [(_norm_div_kind(m.group(1)), _expand_ordinal_list(m.group(2))) for m in _DIV_SEG_RE.finditer(chain_text)]
    if not segs:
        return []
    if len(segs) == 1:
        k, ords = segs[0]
        if k not in ("seccion", "capitulo"):
            return []
        return [(k, o, ()) for o in ords]

    # If the chain uses bottom-up Spanish genitives ("Capítulo II de la Sección IX",
    # "Sección I del Capítulo II del Título V"), the FIRST segment is the deepest target
    # and the following segments are its enclosing containers (nearest-first).
    if re.search(r"\b(?:del|de\s+la)\b", chain_text, re.I) and segs[0][0] in ("seccion", "capitulo"):
        tgt_kind, tgt_ords = segs[0]
        containers = tuple((k, ords[0]) for k, ords in segs[1:] if ords)
        return [(tgt_kind, o, containers) for o in tgt_ords]

    # Otherwise pick the deepest segment by DIV_RANK (top-down comma chains like
    # "Libro I, Título VI, Capítulo VII, Sección VI")
    deepest_idx = max(range(len(segs)), key=lambda i: DIV_RANK.get(segs[i][0], 0))
    tgt_kind, tgt_ords = segs[deepest_idx]
    if tgt_kind not in ("seccion", "capitulo"):
        return []
    containers_raw = [
        (segs[i][0], segs[i][1][0])
        for i in range(len(segs))
        if i != deepest_idx and segs[i][1] and DIV_RANK.get(segs[i][0], 0) < DIV_RANK.get(tgt_kind, 0)
    ]
    containers_raw.sort(key=lambda p: DIV_RANK.get(p[0], 0), reverse=True)
    containers = tuple(containers_raw)
    return [(tgt_kind, o, containers) for o in tgt_ords]


def _resolve_dotted_nr(
    nr: str,
    target_norm_id: str,
    known_articles: dict[str, set[str]] | None,
) -> str:
    """Resolve decimal `N.M` labels (e.g. `132.1` -> `132-1` in CNA, `338.2` -> `338` in CGP).

    Thousands-separated article numbers (`1.732`, `2.370`) normalize to bare `1732`, `2370`.
    """
    if re.match(r"^[12]\.\d{3}$", nr):
        return nr.replace(".", "")
    dm = re.match(r"^(\d+)\.(\d+)$", nr)
    if not dm:
        return nr
    art, sub = dm.group(1), dm.group(2)
    if known_articles is not None:
        norm_arts = known_articles.get(target_norm_id)
        if norm_arts is not None and f"{art}-{sub}" in norm_arts:
            return f"{art}-{sub}"
    return art


def _resolve_suffixed_nr(
    nr: str,
    target_norm_id: str,
    known_articles: dict[str, set[str]],
) -> str:
    """Resolve `99` -> `99-1` when IMPO labels the target's only article 99 that way.

    Applies only if plain `N` does not exist and exactly one variant `N-*` exists and it is numeric.
    With zero or several variants, or a Latin/letter suffix (`99-BIS` is another article), it stays a fault.
    """
    if not nr.isdigit():
        return nr
    arts = known_articles.get(target_norm_id)
    if not arts or nr in arts:
        return nr
    variants = [a for a in arts if a.startswith(f"{nr}-")]
    if len(variants) == 1 and variants[0][len(nr) + 1 :].isdigit():
        return variants[0]
    return nr


def _annexed_series(arts: set[str] | None) -> set[str]:
    """Return `{"1", ..., "N"}` when `arts` holds the complete series `1-1 ... 1-N` (N >= 3, M-04), else `{}`."""
    subs = {a[2:] for a in arts or () if re.match(r"^1-\d+$", a)}
    return subs if len(subs) >= 3 and subs == {str(k) for k in range(1, len(subs) + 1)} else set()


def _resolve_series_nr(
    nr: str,
    target_norm_id: str,
    known_articles: dict[str, set[str]],
    *,
    src_nr: str = "",
) -> str:
    """Resolve `artículo 6` -> `1-6` in a norm whose art. 1 approves a regulation stored as `1-1 ... 1-N`.

    Citations written inside the regulation (`src_nr` = `1-K` of the same norm) use its own numbering, so
    `artículo 2` is `1-2` and not the outer art. 2. From anywhere else, only a number with no plain article is read so.
    """
    arts = known_articles.get(target_norm_id)
    series = _annexed_series(arts)
    if nr not in series:
        return nr
    inside = src_nr.startswith("1-") and src_nr[2:] in series
    return f"1-{nr}" if inside or nr not in (arts or ()) else nr


EMBEDDED_ART_HEADING_RE = re.compile(r"(?-i:ART[IÍ]CULO)\s+(\d+)\s*[º°]?\s*(?=[:.(]|[A-ZÁÉÍÓÚÑ])")
EMBEDDED_DIV_HEADING_RE = re.compile(r"(?:CAP[IÍ]TULO|SECCI[OÓ]N)\s+([IVXLC]+)\b")


def _embedded_regulation(plain: str, host_nr: str) -> tuple[set[int], set[str], set[tuple[str, str]]]:
    """Find a regulation that IMPO gives as plain text inside one article.

    Returns `(heading_offsets, article_numbers, divisions)`. Two layouts exist:
      * one article holding the whole text ("... ARTÍCULO 1 (Ámbito). ... ARTÍCULO 2 (...)", Decreto 240/020):
        at least 3 headings numbered 1, 2, 3, ... without gaps;
      * article `1-5` of a series opening with its own original heading "ARTICULO 5º." (Decretos 149/979, 647/979).
    """
    own = re.match(r"Art[ií]culo\s+(\d+)\s*[º°]?\s*\.", plain, re.I)
    if own and host_nr.endswith(f"-{own.group(1)}"):
        return {0}, set(), set()
    heads = list(EMBEDDED_ART_HEADING_RE.finditer(plain))
    nums = [int(h.group(1)) for h in heads]
    if len(nums) < 3 or nums != list(range(1, len(nums) + 1)):
        return set(), set(), set()
    divs = [d for d in EMBEDDED_DIV_HEADING_RE.finditer(plain)]
    offsets = {h.start() for h in heads} | {d.start() for d in divs}
    div_keys = {(_norm_div_kind(d.group(0).split()[0]), d.group(1)) for d in divs}
    return offsets, {str(n) for n in nums}, div_keys


_TARIFF_NOMENCLATURE = (
    r"(?:N\.?C\.?M\.?|Nomenclatura\s+Com[uú]n(?:\s+del?\s+(?:MERCOSUR|Mercosur))?|Sistema\s+Armonizado"
    r"|Arancel\s+Externo\s+Com[uú]n|A\.?E\.?C\.?)\b"
)
_TARIFF_QUAL_RE = re.compile(
    # "capítulo 87 de la NCM", "Capítulo 74 del Sistema Armonizado"
    r"^\s*,?\s*(?:de\s+la\s+|del?\s+|de\s+)?" + _TARIFF_NOMENCLATURE
    # "Capítulos 61 y 62 y las Posiciones 4203.10", "Capítulo 74 y Partida 8544.11.00.00", "capítulos 61 y 62 y las partidas arancelarias: 420..."
    + r"|^\s*,?\s*(?:y|e|o)\s+(?:los\s+productos\s+de\s+la\s+|las?\s+|los\s+)?(?:Posici[oó]n(?:es)?|Partidas?(?:\s+arancelarias?)?|Subpartidas?|[ÍI]tems?)\s*:?\s*\d{4}(?:\.\d{1,2})*\b",
    re.I,
)


def _ncm_qualifies(after: str) -> bool:
    """True when the text right after a division citation makes it a customs-tariff chapter (P2).

    Only the expression attached to the division counts: "capítulo 87 de la NCM" or a division
    followed directly by tariff positions. A tariff mention later in the clause does not turn a
    normative division into a tariff one ("Se aplica el Capítulo III de la presente ley a los bienes
    de la NCM ..." keeps its internal citation).
    """
    return bool(_TARIFF_QUAL_RE.match(after))


def _law_number_re(regulated_norm_id: str) -> str | None:
    num = re.match(r"^[\w-]+/(\d+)-\d{4}$", regulated_norm_id)
    if not num:
        return None
    n = int(num.group(1))
    return r"(?:" + re.escape(f"{n:,}".replace(",", ".")) + "|" + str(n) + r")(?![\d.]\d)"


def _mentions_regulated_law(plain: str, regulated_norm_id: str) -> bool:
    """True if the article names the law it regulates: a bare "la Ley", "la ley que se reglamenta" or its number."""
    pats = [
        r"\b(?:la|dicha|esa|citada|referida|mencionada)\s+ley\b(?!\s*(?:N[º°o\.]|n[uú]mero|\d|de\s+[A-ZÁÉÍÓÚ]))",
        r"\bley\s+que\s+se\s+reglament[ae]\b",
    ]
    num_re = _law_number_re(regulated_norm_id)
    if num_re:
        pats.append(r"\bley\s+(?:N[º°o\.]*\s*)?" + num_re)
    return any(re.search(p, plain, re.I) for p in pats)


_SELF_DECREE_RE = re.compile(
    r"^\s*(?:,\s*)?(?:del?\s+)?(?:est[ea]|presente|dicho|citado|mismo)\s+(?:decreto|reglamento|resoluci[oó]n)\b", re.I
)
_NORM_WORD_RE = re.compile(r"\b(?:Ley|Decreto|C[oó]digo|Constituci[oó]n|Texto\s+Ordenado|TOCAF|Reglamento)\b", re.I)


def _regulated_law_context(plain: str, pos: int, after: str, regulated_norm_id: str) -> bool:
    """Guard for rebinding a bare decree citation to the regulated law: nothing in the text names another norm.

    Rejected: a qualifier for the decree itself right after ("del presente Decreto"), any norm named in
    the next words ("artículo 26 de la Ley N° 16.170"), and a different norm named last before the
    citation ("artículo 117 de la Ley N° 17.164 ... (Art. 45)").
    """
    if _SELF_DECREE_RE.match(after) or _NORM_WORD_RE.search(after[:60]):
        return False
    named = [
        mm
        for mm in _NAMED_NORM_CS_RE.finditer(plain[:pos])
        if not re.search(r"\b(?:presente|este|dicho)\s+$", plain[max(0, mm.start() - 12) : mm.start()], re.I)
    ]
    if named:
        last = named[-1]
        if last.group(1) != "Ley":
            return False
        num = re.match(r"\s*(?:N[º°o\.]*|n[uú]mero)?\s*(\d[\d.]*\d|\d)", plain[last.end() : last.end() + 20])
        num_re = _law_number_re(regulated_norm_id)
        if num and (not num_re or not re.fullmatch(num_re, num.group(1))):
            return False
    return True


# Capitalized norm names only: "constitución de sociedades" is not the Constitution
_NAMED_NORM_CS_RE = re.compile(
    r"\b(Ley|Decreto(?:[\s\-]+Ley)?|C[oó]digo|Constituci[oó]n|TOCAF|Texto\s+Ordenado|Reglamento)\b"
)


_REWORDED_NOTE_RE = re.compile(r"dio\s+nueva\s+redacci[oó]n\s+a\s*:?\s*</", re.I)


def build_reworded_into(parsed_map: dict[str, ParsedNorm], max_own_articles: int = 10, min_rewordings: int = 10) -> dict[str, str]:
    """Short amending laws whose text lives in the law they re-worded (MODEL M-15 note, Track B).

    Ley 10.757 (1946) has six articles; its art. 1 is "(*)" and IMPO notes that it "dio nueva redacción
    a" 86 articles of the Ley Orgánica Militar 10.050. Later laws cite "artículo 276 de la Ley Orgánica
    Militar Nº 10.757": article 276 is 10.050's, in the 1946 wording. A norm qualifies when it has at
    most `max_own_articles` articles and one collapsed article re-worded at least `min_rewordings`
    articles of a single norm; it maps to that norm.
    """
    out: dict[str, str] = {}
    for nid, norm in parsed_map.items():
        arts = [nd for nd in norm.nodes if nd.kind == "articulo"]
        collapsed_cnt = sum(1 for nd in arts if nd.collapsed)
        if not arts or (len(arts) > max_own_articles and collapsed_cnt * 2 < len(arts)):
            continue
        best: tuple[int, str] | None = None
        total_counts: dict[str, int] = {}
        for nd in arts:
            if not nd.collapsed or not nd.raw_notes:
                continue
            m = _REWORDED_NOTE_RE.search(nd.raw_notes)
            if not m:
                continue
            counts: dict[str, int] = {}
            for href in re.findall(r"href=[\"']([^\"']+)[\"']", nd.raw_notes[m.end() :]):
                tgt, _ = parse_impo_href(href)
                if tgt and tgt != nid:
                    counts[tgt] = counts.get(tgt, 0) + 1
                    total_counts[tgt] = total_counts.get(tgt, 0) + 1
            for tgt, c in counts.items():
                if c >= min_rewordings and (best is None or c > best[0]):
                    best = (c, tgt)
        if best is None and total_counts:
            top_tgt, top_c = max(total_counts.items(), key=lambda kv: kv[1])
            if top_c >= min_rewordings and top_c * 4 >= sum(total_counts.values()) * 3:
                best = (top_c, top_tgt)
        if best:
            out[nid] = best[1]
    return out


_UPPER_TITLE_RE = re.compile(r"^\s*[-–—]\s*[A-ZÁÉÍÓÚÑÜ][A-ZÁÉÍÓÚÑÜ ,\.]{2,90}?(?=\s+(?:del?|de\s+la)\s+[A-ZÁÉÍÓÚÑ])")
_PAREN_TITLE_RE = re.compile(r"^\s*[-–—]\s*[^()\-–—;]{2,90}?\)\s*(?=(?:del?|de\s+la)\s+[A-ZÁÉÍÓÚÑ])")


def _skip_division_title(after: str, before: str) -> str:
    """Drop a heading title written right after a division ("- DE LAS FALTAS ...") so the norm named
    after it binds the division. The lowercase form only counts when it closes a parenthesis opened
    before the division."""
    m = _UPPER_TITLE_RE.match(after)
    if m:
        return " " + after[m.end() :].lstrip()
    if before.count("(") > before.count(")"):
        m = _PAREN_TITLE_RE.match(after)
        if m:
            return " " + after[m.end() :]
    return after


_ENUM_ITEM_RE = re.compile(r"(?:^|(?<=[\s.;:]))([a-z]|\d{1,2})\)\s+")
_CRIME_LIST_RE = re.compile(r"\bdelitos?\s+previstos?\s+en\s+el\s+(C[oó]digo\s+Penal)\b", re.I)
_CRIME_LIST_END_RE = re.compile(
    r"\b(?:ley(?:es)?|decretos?|c[oó]digos?|constituci[oó]n|este|esta|presente)\b|[.;:](?=\s+(?-i:[A-ZÁÉÍÓÚÑ]))", re.I
)


def _label_rank(label: str) -> int:
    return int(label) if label.isdigit() else ord(label) - ord("a") + 1


def _enumeration_scopes(plain: str) -> list[tuple[int, int, str, str]]:
    """Spans of `plain` whose bare citations belong to a norm named by an enumeration header.

    Returns `(start, end, norm_name, rule)`:
    - "enum_item_header": each item of a lettered or numbered list that opens with a norm and a
      colon ("a) Decreto N° 385/994: artículo 2 ...; artículos 18 y 21. b) Decreto N° 370/010: ...").
      The scope runs from the colon to the next item of the same series, crossing semicolons.
      Needs at least two consecutive items; an item without a norm header has no scope.
    - "crime_list_header": the parenthesised crime list after "delitos previstos en el Código Penal",
      up to the first named instrument, self-qualifier or sentence break (CPP art. 81-BIS).
    Explicit qualifiers after a citation still win (`_resolve_binding` consults the header last).
    """
    scopes: list[tuple[int, int, str, str]] = []
    # Items that open with a norm and a colon. Labels inside an item ("literales d) y e)") never open one.
    headed: list[tuple[re.Match[str], int, str]] = []
    for it in _ENUM_ITEM_RE.finditer(plain):
        hm = LEADING_NORM_RE.match(plain, it.end())
        colon = re.compile(r"\s*:").match(plain, hm.end()) if hm else None
        if colon:
            headed.append((it, colon.end(), re.sub(r"\s+", " ", hm.group(1)).strip()))
    # Runs of consecutive labels: a), b), c) ... or 1), 2), 3) ...
    runs: list[list[tuple[re.Match[str], int, str]]] = []
    for h in headed:
        lab = h[0].group(1)
        prev = runs[-1][-1][0].group(1) if runs else None
        if prev is not None and prev.isdigit() == lab.isdigit() and _label_rank(lab) == _label_rank(prev) + 1:
            runs[-1].append(h)
        else:
            runs.append([h])
    for run in runs:
        if len(run) < 2:
            continue
        for k, (it, start, name) in enumerate(run):
            if k + 1 < len(run):
                end = run[k + 1][0].start()
            else:
                brk = re.compile(r"\.\s+(?=[A-ZÁÉÍÓÚÑ])").search(plain, start)
                end = brk.start() if brk else len(plain)
            # A following sibling with no norm of its own also ends the inherited scope.
            label = it[1]
            for sibling in _ENUM_ITEM_RE.finditer(plain, start, end):
                if (sibling[1].isdigit() == label.isdigit()
                        and _label_rank(sibling[1]) == _label_rank(label) + 1
                        and plain[start:sibling.start()].rstrip().endswith((".", ";"))):
                    end = sibling.start()
                    break
            scopes.append((start, end, name, "enum_item_header"))
    for cm in _CRIME_LIST_RE.finditer(plain):
        stop = _CRIME_LIST_END_RE.search(plain, cm.end())
        scopes.append((cm.end(), stop.start() if stop else len(plain), cm.group(1), "crime_list_header"))
    return scopes


class CitationContext:
    """Evidence from the same parsed snapshot. Only consult laws already named or modified."""

    def __init__(self, parsed: dict[str, ParsedNorm]):
        self.parsed = parsed
        self.titles: dict[str, list[str]] = {}
        for nid, norm in parsed.items():
            if nid.startswith("leyes/") and norm.nombre:
                self.titles.setdefault(fold(norm.nombre), []).append(nid)

    def title_owner(self, title: str, host: ParsedNorm, article: str = "") -> str | None:
        candidates = [nid for nid in self.titles.get(fold(title), [])
                      if nid != host.norm_id and 0 < (self.parsed[nid].anio or 0) <= (host.anio or 0)]
        if article and len(candidates) > 1:
            candidates = [nid for nid in candidates if self.text(nid, article)]
        return candidates[0] if len(candidates) == 1 else None

    def text(self, nid: str, nr: str) -> str:
        if nid not in self.parsed:
            return ""
        return next((fold(strip_html(nd.raw_text)) for nd in self.parsed[nid].nodes
                     if nd.kind == "articulo" and nd.nr == nr), "")


def _corroborated_owner(context: CitationContext, host: ParsedNorm, changes: dict[str, set[str]],
                        nr: str, plain: str, pos: int, law_index: dict[str, str] | None) -> str | None:
    """Look for independent textual support for an implicit reference."""
    if not nr.isdigit():
        return None
    prefix = plain[:pos]
    title = fold(host.nombre).removesuffix(". modificacion")
    if (title != fold(host.nombre) and title.startswith("ley de ")
            and plain.startswith("(Transitorio)") and not LEADING_NORM_RE.search(plain)):
        target = context.title_owner(title, host)
        if target and context.text(target, nr):
            return target
    # In a decree, a descriptive phrase immediately before a bare citation can
    # match the caption or subject of the regulated article verbatim.
    if host.regulated_norm_id:
        phrase = re.search(r"([\wáéíóú]+ (?:de )?[\wáéíóú]+)(?: previsto en el | $)", prefix, re.I)
        if phrase:
            words = fold(phrase[1])
            if (len(words) >= 15 and min(map(len, words.split())) >= 5
                    and words in context.text(host.regulated_norm_id, nr)):
                return host.regulated_norm_id
    if not law_index:
        return None
    # "tales [noun] (artículo N)" resumes a recently named subject and the next
    # article of the same numbered law. Require both the noun and the sequence.
    resumed = re.search(r"\btales (\w{6,}) \($", prefix, re.I)
    if resumed:
        previous = re.search(r"\b" + re.escape(resumed[1]) + r" [^.;]{1,140} artículo " + str(int(nr) - 1)
                             + r" de la (" + _LAW_PREFIX + r"\d[\d.]*\d) de " + _DATE_WORDS
                             + r"\. [^.;]{0,160}$", prefix, re.I)
        if previous:
            target = _lookup_norm_name(previous[1], host.norm_id, set(), set(), law_index)[0]
            if target != host.norm_id and context.text(target, nr):
                return target
    named = {_lookup_norm_name(m[1], host.norm_id, set(), set(), law_index)[0]
             for m in LEADING_NORM_RE.finditer(plain)}
    named.discard(host.norm_id)
    if len(named) == 1:
        target = next(iter(named))
        body = context.text(target, nr)
        if body:
            # An identical long phrase in a subdivision is stronger than adjacent numbers alone.
            literal = re.search(r"literal ([A-Z])\) del $", prefix, re.I)
            if literal and literal[1].lower() + ")" in body:
                words = fold(prefix).split()
                if any(" ".join(words[j:j + 10]) in body for j in range(len(words) - 9)):
                    return target
            if (target in changes and re.search(r"artículo " + str(int(nr) - 1) + r" de la ley ", prefix, re.I)
                    and re.search(r"artículo " + str(int(nr) - 1) + r" de la ley ", plain[pos:], re.I)):
                return target
    # Several laws amended, only one of them named for the subject in the host title.
    if len(changes) > 1 and not named and title:
        candidates = [t for t, labels in changes.items() if len(labels) >= 4
                      and t in context.parsed and context.text(t, nr)
                      and fold(context.parsed[t].nombre).startswith("ley de ")
                      and fold(context.parsed[t].nombre).removeprefix("ley de ") in title]
        if len(candidates) == 1:
            return candidates[0]
    return None


def _amendments(norm: ParsedNorm) -> dict[str, set[str]]:
    """Only links in the IMPO amendment note, excluding subsequent editorial notes."""
    changes: dict[str, set[str]] = {}
    for nd in norm.nodes:
        for note in re.split(r"(?i)<font\b", nd.raw_notes or ""):
            if not (_REWORDED_NOTE_RE.search(note) or re.search(r"agregó a:\s*</", note, re.I)):
                continue
            for href in re.findall(r"""href=["']([^"']+)["']""", note):
                tgt, nr = parse_impo_href(href)
                if not tgt or tgt == norm.norm_id:
                    continue
                labels = changes.setdefault(tgt, set())
                if nr:
                    labels.add(nr)
                elif span := re.search(r"\(artículos (\d+) a (\d+)\)", strip_html(note), re.I):
                    if 0 < int(span[2]) - int(span[1]) < 500:
                        labels.update(str(i) for i in range(int(span[1]), int(span[2]) + 1))
    return changes


def _amended_owner(changes: dict[str, set[str]], nr: str, prefix: str, tail: str,
                   norm: ParsedNorm, known: dict[str, set[str]]) -> str | None:
    exact = [tgt for tgt, labels in changes.items() if nr in labels]
    if len(exact) == 1 and re.match(
        r"\s*,?\s*(?:en la redacción dada por el artículo \d+|incorporado por la presente ley|"
        r"sustitu[ií]do por el que antecede|,? que pasa a ser \d+)", tail, re.I
    ):
        return exact[0]
    if len(changes) != 1 or LEADING_NORM_RE.search(prefix):
        return None
    target, labels = next(iter(changes.items()))
    if nr not in known.get(target, set()):
        return None
    if nr in labels and len(known[norm.norm_id]) <= 10:
        return target
    # Short amending acts or expressly titled modifications with several concordant notes.
    if len(labels) >= 4 and (len(known[norm.norm_id]) <= 10 or "MODIFICACION" in fold(norm.nombre).upper()):
        return target
    return None


_DATE_WORDS = r"\d+[º°]? de [a-záéíóú]+ de \d{4}"
_DATED_LAW = r"ley del? " + _DATE_WORDS


def _matches_law_date(owner: str, iso_date: str) -> bool:
    months = "enero febrero marzo abril mayo junio julio agosto setiembre octubre noviembre diciembre".split()
    parts = iso_date.split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts) or not 1 <= int(parts[1]) <= 12:
        return False
    year, month, day = parts
    return fold(owner).replace("septiembre", "setiembre").endswith(
        f" {int(day)} de {months[int(month) - 1]} de {year}"
    )


def _qualified_owner(prefix: str, tail: str, regulated: str | None) -> str | None:
    """Additional explicit owners for otherwise unqualified article mentions."""
    if prefix.endswith("penales (") and "Código Penal" in prefix:
        return "Código Penal"
    item = re.search(r"(?:; |leyes (?:Nos\.|números) )(\d{1,2}\.\d{3}), $", prefix, re.I)
    if item and re.search(r"\(leyes (?:Nos\.|números) [^()]*$", prefix, re.I):
        return "Ley " + item[1]
    dated_item = re.search(r"; (\d{1,2}\.\d{3}), de " + _DATE_WORDS
                           + r", artículo \d+, inciso [a-z]\) y $", prefix, re.I)
    if dated_item:
        return "Ley " + dated_item[1]
    if re.match(r" y (?:las limitaciones del artículo \d+ de aquella ley|"
                r"modificaciones [^.;]{1,60} conforme art\. \d+ de la Ley de referencia)", tail, re.I):
        names = {m[1] for m in LEADING_NORM_RE.finditer(prefix)}
        if len(names) == 1:
            return names.pop()
    if re.search(r"\bcon la salvedad de que [^.;]{1,100}$", prefix, re.I):
        dated = re.search(r"de la (" + _DATED_LAW + r"), con la salvedad de que [^.;]+$", prefix, re.I)
        if dated:
            return dated[1]
    pair = re.match(r"\s+(?:al )?del artículo \d+ de la (" + _LAW_PREFIX + r"\d[\d.]*\d)\b", tail, re.I)
    if pair and re.search(r"régimen del $", prefix, re.I):
        return pair[1]
    sub = re.match(r"\s+\(numerales? [\dº°, y]+ de la (" + _LAW_PREFIX + r"\d[\d.]*\d)\b", tail, re.I)
    if sub:
        return sub[1]
    if regulated and re.match(r" y (?:primero|segundo|tercero) del artículo \d+,? de la ley que se reglamenta", tail, re.I):
        return regulated
    if re.match(r"\s*(?:ro\. )?de la reglamentación del artículo \d", tail, re.I):
        approved = re.match(r".{0,85}?,? aprobada por el (decreto \d+/\d{3,4})", tail, re.I)
        return approved[1] if approved else "<reglamentación>"
    typo = re.match(r" del Dreceto-Ley N[º°] ([\d.]+\d)", tail, re.I)
    if typo:
        return "Decreto-Ley " + typo[1]
    if re.match(r' del "TOCAF \d{4}"', tail, re.I):
        return "TOCAF"
    instrument = re.match(
        r"\s*(?:, letra [A-Z]\) )?(?:del denominado |de la )"
        r"(Acto Institucional N[º°] \d+|ley de Registro Cívico Nacional|" + _DATED_LAW + r")\b", tail, re.I)
    if instrument:
        return instrument[1]
    charter = re.search(r"(Carta Orgánica(?: del [^.;(]{1,60})?)(?:, con excepción de los | \()$", prefix, re.I)
    if charter:
        return charter[1]
    table = re.search(r"(Ley Accidentes del Trabajo), $", prefix, re.I)
    if table:
        return table[1]
    if re.search(r"\b(?:excepto|salvo) lo dispuesto en el (?:inciso [A-Z]\) del )?$", prefix, re.I):
        owner = re.search(r"((?:decreto \d+/\d{3,4}|" + _LAW_PREFIX + r"[\d.]+)) de " + _DATE_WORDS
                          + r" (?:excepto|salvo) lo dispuesto en el (?:inciso [A-Z]\) del )?$", prefix, re.I)
        if owner:
            return owner[1]
    if re.search(r"\ben sus $", prefix, re.I):
        names = {m[1] for m in LEADING_NORM_RE.finditer(prefix)}
        if len(names) == 1 and re.search(r"\bvigencia del decreto-ley\b", prefix, re.I):
            return names.pop()
    if re.search(r"\benumérese el art\. \d+ bis como $", prefix, re.I):
        names = {m[1] for m in LEADING_NORM_RE.finditer(prefix)}
        if len(names) == 1:
            return names.pop()
    if re.search(r"Deróganse los $", prefix, re.I):
        repeal = re.match(r"; letras [^.;]{1,180} de los artículos [\d, y]+ del (decreto \d+/\d{3,4})", tail, re.I)
        if repeal:
            return repeal[1]
    return None


_QUOTED_CODE = re.compile(
    r'(?:Sustitúyense|Modifícase|Agrégase) [^:"]{1,100} del (Código [^,":]{1,44})'
    r'(?:(?:, el que quedará redactado)? en la siguiente forma|, los siguientes incisos): "([^"]+)"', re.I,
)


# Enumerations interrupted by qualifications. Keep source offsets and snippets intact.
_CAPTIONED_ITEMS = re.compile(
    r"\s*\([^()]{2,64}\)(?P<items>(?:\s*[,y]\s*\d+\s*\([^()]{2,64}\))+)"
    r"\s+y\s+los\s+aspectos\s+complementarios\s+que\s+se\s+establecen\s+en\s+la\s+"
    r"(?P<law>" + _LAW_PREFIX + r"\d[\d.]*\d)\b", re.I,
)
_QUALIFIED_SERIES = re.compile(
    r"\s*,\s*inciso\s+final;\s*(?P<first>\d+(?:;\s*\d+)*)"
    r",\s*sin perjuicio de lo dispuesto en los art[íi]culos\s+(?P<middle>[\d, ]+),"
    r"\s*incisos?\s+\d+\.o(?: y \d+\.o)?;\s*(?P<last>[\d, y]+?)\s+de la "
    r"(?P<law>" + _LAW_PREFIX + r"\d[\d.]*\d)\b", re.I,
)


def _article_series(plain: str, m: re.Match[str]) -> tuple[str, str] | None:
    """Return all labels and the explicit owner of an interrupted list."""
    if not re.match(r"art[íi]culos\b", m[0], re.I):
        return None
    tail = plain[m.end():m.end() + 480]
    captions = _CAPTIONED_ITEMS.match(tail)
    if captions:
        extra = re.findall(r"[,y]\s*(\d+)\s*\(", captions["items"])
        return ", ".join([m[1], *extra]), captions["law"]
    crimes = re.match(r" \([^()]+\)((?:[,y ]+\d+ \([^()]+\))+?) de ese cuerpo normativo", tail, re.I)
    if crimes and re.search(r"delitos previstos en los $", plain[:m.start()], re.I):
        names = {n[1] for n in LEADING_NORM_RE.finditer(plain[:m.start()])}
        if len(names) == 1:
            return ", ".join([m[1], *re.findall(r"(\d+) \(", crimes[1])]), names.pop()
    exception = re.match(r" con excepción de las situaciones [^.;:]{1,150} y (\d+) de la ("
                         + _LAW_PREFIX + r"\d[\d.]*\d)\b", tail, re.I)
    if exception:
        return m[1] + ", " + exception[1], exception[2]
    dated = re.match(r"\) apartado [A-Z]\) y (\d+) de la (" + _DATED_LAW + r")", tail, re.I)
    if dated:
        return m[1] + ", " + dated[1], dated[2]
    series = _QUALIFIED_SERIES.match(tail)
    if series:
        return m[1] + ", " + series["first"].replace(";", ", "), series["law"]
    # Second explicit 'artículos' in the same list. Inciso numbers are not articles.
    last = re.match(
        r"\s*,\s*incisos?\s+\d+\.o(?: y \d+\.o)?;\s*([\d, y]+?)\s+de la "
        r"(" + _LAW_PREFIX + r"\d[\d.]*\d)\b", tail, re.I,
    )
    if last:
        return m[1] + ", " + last[1], last[2]
    return None


def extract_track_b(
    norm: ParsedNorm,
    in_scope_bases: set[str],
    in_scope_norms: set[str] | None = None,
    known_articles: dict[str, set[str]] | None = None,
    law_index: dict[str, str] | None = None,
    reworded_into: dict[str, str] | None = None,
    context: CitationContext | None = None,
) -> TrackBResult:
    """Extract Spanish prose citations from `textoArticulo` of live, non-collapsed nodes.

    `reworded_into` (see `build_reworded_into`) sends a citation of article N of a short amending law
    that has no article N to the law it re-worded, when that law has article N.
    """
    res = TrackBResult()
    # Always know the host norm's own article labels for decimal resolution (`132.1` -> `132-1` vs `132`)
    local_known: dict[str, set[str]] = dict(known_articles or {})
    local_known.setdefault(
        norm.norm_id,
        {nd.nr for nd in norm.nodes if nd.kind in ("articulo", "disposicion")},
    )

    amendments = _amendments(norm)
    # A decree may declare its scope only in the opening approval or regulatory note.
    regulation = re.search(r"Reglamentario/a de: [^:]+? artículo (\d+)\b",
                           " ".join(strip_html(norm.norm_refs_html or "").split()), re.I)
    opening = next((" ".join(strip_html(nd.raw_text).split()) for nd in norm.nodes
                    if nd.kind == "articulo" and nd.raw_text), "")
    approval = re.match(r"Aprobar la Reglamentación del Artículo (\d+)[º°]? de la ("
                        + _LAW_PREFIX + r"\d[\d.]*\d)\b", opening, re.I)
    chapter_replacement = re.match(r"Sustitúyese el capítulo [IVXLCDM]+ de la (" + _DATED_LAW
                                   + r") y todas las disposiciones [^:]+ por las siguientes:", opening, re.I)
    replacement = re.match(r"Decláranse derogadas [^()]{1,140} del (Código [^()]{1,50}) vigente "
                           r"\(artículos (\d+) a (\d+) inclusives del mismo\)", opening, re.I)
    host_has_titles = any(nd.kind == "titulo" for nd in norm.nodes)
    max_host_art = max((int(a) for a in local_known[norm.norm_id] if a.isdigit()), default=0)
    decree_mentions_law = bool(
        norm.regulated_norm_id
        and norm.norm_id.startswith("decretos/")
        and any(
            _mentions_regulated_law(re.sub(r"\s+", " ", strip_html(nd.raw_text)), norm.regulated_norm_id)
            for nd in norm.nodes
            if nd.live and not nd.collapsed and nd.raw_text
        )
    )

    for node in norm.nodes:
        # Skip collapsed amending articles (M-13) and repealed editorial stubs (M-12)
        if node.collapsed or not node.live or not node.raw_text:
            continue
        plain = re.sub(r"\s+", " ", strip_html(node.raw_text)).strip()
        # Skip amending-intro stubs ending in `: (*)` (M-13 variant, e.g. `leyes/16603-1994` art. 2)
        if AMENDING_COLLAPSED_LEAD_RE.match(plain):
            continue
        # Strip TOCAF-style trailing `Fuente:` historical provenance credits (M-15)
        plain = FUENTE_CREDIT_RE.sub("", plain).strip()
        # Strip verbatim replacement bodies embedded after `por los siguientes:` / `redactados de la siguiente forma:`
        plain = EMBEDDED_REPLACEMENT_RE.sub("", plain).strip()
        # Strip leading parenthetical article rubric "(Denominación del Capítulo XIX...).-"
        plain = re.sub(r"^\([^)]{1,140}\)\s*\.\s*[-–—]\s*", "", plain).strip()
        if not plain:
            continue

        # Detect colon-introduced enumeration headed by a single external norm in the lead-in sentence
        # (e.g. Ley 19.438 art. 6: "Abátense las asignaciones ... en la Ley N° 19.355 ... con destino a: 1) ... 2) ...")
        # OR an article-level Code renumbering/correction lead sentence (e.g. Ley 5.392 art. 6:
        # "Las disposiciones ... del Código de Comercio ... debiendo corregirse ... en las nuevas ediciones de ese Código ...").
        list_header_pos = -1
        list_header_norm: tuple[str, bool, bool] | None = None
        colon_m = re.match(r"^([^:]{15,500}):\s*(?:1\s*(?:[º°o]?\)|[-–—])|A\)|a\))", plain)
        if colon_m:
            lead_clause = re.split(r"(?<![A-Z0-9])\.\s+", colon_m.group(1))[-1]
            lead_norms = list(LEADING_NORM_RE.finditer(lead_clause))
            if len(lead_norms) == 1:
                resolved = _lookup_norm_name(
                    re.sub(r"\s+", " ", lead_norms[0].group(1)).strip(),
                    norm.norm_id,
                    in_scope_bases,
                    in_scope_norms or set(),
                    law_index,
                )
                if not resolved[1]:  # external norm
                    list_header_pos = colon_m.end(1)
                    list_header_norm = resolved
            elif (
                not lead_norms
                and norm.regulated_norm_id
                and re.search(
                    r"\bde\s+(?:la\s+)?(?:ley|norma)\s+(?:que\s+se\s+reglament[ae]|reglamentada)\b",
                    lead_clause,
                    re.I,
                )
            ):
                reg_id = norm.regulated_norm_id
                if reg_id != norm.norm_id:
                    in_sc = (norm_base(reg_id) in in_scope_bases) or (reg_id in (in_scope_norms or set()))
                    list_header_pos = colon_m.end(1)
                    list_header_norm = (reg_id, False, in_sc)
        else:
            first_sent_m = re.match(r"^([^.]{30,500})\.\s+", plain)
            if first_sent_m and re.search(
                r"\b(?:corregirse|rectificad[oa]s?|renumerad[oa]s?)\b.*\b(?:ese|dicho)\s+c[oó]digo\b",
                first_sent_m.group(1),
                re.I,
            ):
                lead_norms = list(LEADING_NORM_RE.finditer(first_sent_m.group(1)))
                if len(lead_norms) == 1:
                    resolved = _lookup_norm_name(
                        re.sub(r"\s+", " ", lead_norms[0].group(1)).strip(),
                        norm.norm_id,
                        in_scope_bases,
                        in_scope_norms or set(),
                        law_index,
                    )
                    if not resolved[1]:
                        list_header_pos = first_sent_m.end(1)
                        list_header_norm = resolved

        # Sanction schedules use parenthesized references to the law named
        # immediately above their columns. Never carry the header into later prose.
        schedule = re.search(
            r"\b(?:de|seg[úu]n)\s+la\s+(Ley\s+(?:N[º°o.]*\s*)?\d[\d.]*)\s*:\s*"
            r"TIPO DE INFRACCI[OÓ]N M[ÍI]NIMO M[ÁA]XIMO\b", plain, re.I,
        )
        schedule_end = len(plain)
        schedule_norm = None
        if schedule:
            schedule_norm = _lookup_norm_name(
                schedule[1], norm.norm_id, in_scope_bases, in_scope_norms or set(), law_index
            )
            next_clause = re.compile(r"\s[b-z]\)\s+[A-ZÁÉÍÓÚÑ]").search(plain, schedule.end())
            if next_clause:
                schedule_end = next_clause.start()
        decree_list = plain.lower().find("siguientes decretos:") if norm.norm_id.startswith("decretos/") else -1
        resources = plain.find("RESUMEN DE RECURSOS")
        # Printed headings in an added section are definitions, not references.
        added_section = re.search(r'\bla siguiente secci[oó]n:\s*SECCI[OÓ]N [^:]{1,120}?"ART[IÍ]CULO \d+\)', plain, re.I)
        # Repeated references can refer back to a named article in this same node.
        explicit_targets: dict[str, set[str]] = {}

        # Relative mentions (separate class per M-15)
        for m in PROSE_RELATIVE_RE.finditer(plain):
            res.relative_mentions.append((node.index, node.nr, m.group(0)))

        emb_heads, emb_arts, emb_divs = _embedded_regulation(plain, node.nr)
        enum_scopes = _enumeration_scopes(plain)

        # Regulatory decree speaking of the law it regulates (see the rebinding below)
        reg_cites_law = bool(
            norm.regulated_norm_id
            and norm.regulated_norm_id != norm.norm_id
            and norm.norm_id.startswith("decretos/")
            and _mentions_regulated_law(plain, norm.regulated_norm_id)
        )
        # Tariff lists may repeat the header for different statutes. The law modifying
        # the tariff is subordinate to the law whose fees are being listed.
        fees = list(re.finditer(
            r"tasas previstas en el artículo \d+ de la (" + _LAW_PREFIX + r"\d[\d.]*\d)"
            r" de " + _DATE_WORDS + r", en la redacción dada por el artículo [^:;]{1,90}:",
            plain, re.I,
        ))
        quotes = list(_QUOTED_CODE.finditer(plain)) if ': "' in plain else []
        host_articles = local_known.get(norm.norm_id, set())
        regulated_articles = local_known.get(norm.regulated_norm_id or "", set())

        # Article citations
        for m in PROSE_ART_RE.finditer(plain):
            # A compound node number can encode an entire annex with its own
            # printed heading "ARTICULO 40º (Control técnico).- ...".
            if (m.start() == 0 and node.nr.endswith("-" + m[1].rstrip("º°ª"))
                    and re.match(r"^\s*\([^)]{1,140}\)\s*\.\s*[-–—]", plain[m.end():])):
                continue
            if m.start() in emb_heads:
                res.embedded_mentions.append((node.index, node.nr, m.group(0)))
                continue
            # Skip embedded article definitions inside historical replacement blocks ("Artículo 1523.-", "\"ARTÍCULO 69 BIS. (", "Artículo 2040. El marido")
            if re.match(r"^\s*\.\s*[-–—]", plain[m.end() : m.end() + 5]):
                continue
            if (
                (m.start() > 0 and plain[m.start() - 1] == '"')
                or re.search(r"(?:^|[.:;]\s+)$", plain[max(0, m.start() - 4) : m.start()])
            ) and re.match(r"^\s*[º°]?\.\s+(?:\(|[A-ZÁÉÍÓÚÑ])", plain[m.end() : m.end() + 12]):
                continue
            # Skip standalone quoted labels like `"ARTÍCULO 26", Artículo 26 de la Ley N° 16.170`
            if m.start() > 0 and plain[m.start() - 1] == '"' and plain[m.end() : m.end() + 1] == '"':
                continue
            # Skip budget/tariff compensation table shorthand ("CONT. ART. 410", "Categoría Art. 86 L", "VALOR $ ARTÍCULO 87", "789 ARTÍCULO 90")
            if re.search(
                r"(?:\b(?:CONT\.|Categor[íi]a)|VALOR\s+\$|\b\d{3,})\s*$",
                plain[max(0, m.start() - 18) : m.start()],
                re.I,
            ):
                continue
            if added_section and m.start() >= added_section.start() and plain[m.end():].startswith(") "):
                continue
            if (re.search(r"\bDIF\.\s+$", plain[max(0, m.start() - 12):m.start()])
                    and re.match(r"^\s+\d{3} \d{3} [Xx] \d+", plain[m.end():])):
                continue
            expr = m.group(1)
            series = _article_series(plain, m)
            before = _clause_before(plain, m.start())
            after = _clause_after(plain, m.end())
            after_sent = _clause_after(plain, m.end(), stop_at_semicolon=False)
            hdr_norm = list_header_norm if (list_header_pos >= 0 and m.start() > list_header_pos) else None
            if schedule and schedule.end() < m.start() < schedule_end and plain[m.start() - 1] == "(":
                hdr_norm = schedule_norm
            elif m.start() >= schedule_end:
                # The generic colon-list rule must also stop at the next paragraph.
                before = before[-(m.start() - schedule_end):]
                hdr_norm = None
            if 0 <= decree_list < m.start():
                decree = re.search(r"\bN[º°o.]+\s*(\d{1,4}/\d{3,4}) de \d{1,2}[º°]? de [a-záéíóú]+ de \d{4}, (?:excepto )?$", before, re.I)
                if decree:
                    hdr_norm = _lookup_norm_name("Decreto " + decree[1], norm.norm_id, in_scope_bases, in_scope_norms or set(), law_index)
            enum_rule = ""
            for sc_start, sc_end, sc_name, sc_rule in enum_scopes:
                if sc_start <= m.start() < sc_end and (
                    sc_rule == "enum_item_header" or plain[m.start() - 1] == "("
                ):
                    hdr_norm = _lookup_norm_name(
                        sc_name, norm.norm_id, in_scope_bases, in_scope_norms or set(), law_index
                    )
                    enum_rule = sc_rule
            bind_trace: list[str] = []
            tgt_norm, is_internal, in_scope = _resolve_binding(
                norm.norm_id,
                before,
                after,
                in_scope_bases,
                in_scope_norms,
                law_index,
                hdr_norm,
                regulated_norm_id=norm.regulated_norm_id,
                after_sentence=after_sent,
                after_loose=_clause_after_loose(plain, m.end()),
                host_has_titles=host_has_titles,
                src_years=citation_year_range(norm, node, plain, m.start()),
                trace=bind_trace,
            )
            tail = plain[m.end():m.end() + 480]
            owner = None
            if (is_internal and norm.regulated_norm_id and decree_mentions_law
                    and plain[m.start()-1:m.start()] == "(" and re.match(r" numeral \d+\)", tail, re.I)
                    and expr not in host_articles and expr in regulated_articles
                    and not LEADING_NORM_RE.search(before)):
                # A self qualifier after the closing parenthesis belongs to the next citation.
                owner = norm.regulated_norm_id
            if is_internal and "default_internal" in bind_trace:
                owner = owner or _qualified_owner(plain[max(0, m.start()-480):m.start()], tail, norm.regulated_norm_id)
                if not owner:
                    owner = next((q[1] for q in quotes if q.start(2) <= m.start() < q.end(2)), None)
                if fees and plain[m.start()-1:m.start()] == "(":
                    header = next((h for h in reversed(fees) if h.end() < m.start()), None)
                    if header and not re.search(r"[:]|\. [A-Z]|\b(?:Ley|Decreto|Código)\b", plain[header.end():m.start()]):
                        owner = header[1]
                if approval and expr.rstrip("°º") == approval[1] and re.match(r", Literal [A-Z]\)", tail, re.I):
                    owner = approval[2]
                if (chapter_replacement and expr.isdigit() and int(expr) > max_host_art
                        and not LEADING_NORM_RE.search(before)):
                    owner = chapter_replacement[1]
                if replacement and expr.isdigit() and int(replacement[2]) <= int(expr) <= int(replacement[3]):
                    owner = replacement[1]
                # A single-letter suffix may instead start a dotted instrument acronym.
                acronym = re.fullmatch(r"(\d+)[º°]? ([LT])", expr)
                if acronym and acronym[2] == "T" and (year := re.match(r"\.O\. (\d{4})", tail)):
                    expr, owner = acronym[1], "T.O. " + year[1]
                if acronym and acronym[2] == "L" and tail.startswith(".O.P.") and "Ley Orgánica Policial" in before:
                    expr, owner = acronym[1], "Ley Orgánica Policial"
                if re.match(r" letra [a-z]\) de la Ley Orgánica Policial", tail, re.I):
                    owner = "Ley Orgánica Policial"
            if series:
                expr, owner = series
            if owner:
                if context and fold(owner).startswith("ley "):
                    named_owner = context.title_owner(owner, norm, expr.rstrip("º°"))
                    if chapter_replacement and owner == chapter_replacement[1]:
                        named_owner = context.title_owner(fold(norm.nombre).removesuffix(". modificacion"), norm)
                        if named_owner:
                            date = context.parsed[named_owner].promulgacion
                            if not date or not _matches_law_date(owner, date):
                                named_owner = None
                    if named_owner:
                        owner = named_owner
                if owner == norm.regulated_norm_id or (context and owner in context.parsed):
                    tgt_norm, is_internal = owner, owner == norm.norm_id
                    in_scope = is_internal or norm_base(owner) in in_scope_bases or owner in (in_scope_norms or set())
                else:
                    tgt_norm, is_internal, in_scope = _apply_historical_guard(
                        _lookup_norm_name(owner, norm.norm_id, in_scope_bases, in_scope_norms or set(), law_index),
                        tail, citation_year_range(norm, node, plain, m.start()),
                    )
                bind_trace = ["qualified_series" if series else "qualified_owner"]
            snippet = plain[max(0, m.start() - 25) : min(len(plain), m.end() + 45)].strip()
            seen_collapsed: list[str] = []
            # "numerales 4º del artículo 24 y 2º, 3º ... del artículo 26":
            # only the first number is an article in the first match.
            if (re.search(r"\b(?:numerales?|incisos?|apartados?)\s+\d+[º°]?\s+del\s+$", before, re.I)
                    and re.match(r"^\s+del art[íi]culo\b", after, re.I)
                    and re.match(r"^\d+\s+y\s+\d+[º°]", expr, re.I)):
                expr = expr.split()[0]
            for raw_nr in _expand_article_list(expr):
                nr = _resolve_dotted_nr(raw_nr, tgt_norm, local_known)
                # Inside an embedded regulation, its own numbering wins over IMPO's outer articles
                if is_internal and nr in emb_arts:
                    res.embedded_mentions.append((node.index, node.nr, f"artículo {nr}"))
                    continue
                suffixed = _resolve_series_nr(
                    nr, tgt_norm, local_known, src_nr=node.nr if is_internal else ""
                )
                if suffixed == nr:
                    suffixed = _resolve_suffixed_nr(nr, tgt_norm, local_known)
                if suffixed != nr:
                    res.suffix_aliased.append((node.nr, tgt_norm, nr, suffixed))
                    nr = suffixed
                ref_norm, ref_internal, ref_in_scope = tgt_norm, is_internal, in_scope
                if EXT_LAW_RE.match(after) or SELF_QUAL_RE.match(after):
                    explicit_targets.setdefault(nr, set()).add(tgt_norm)
                rule = ",".join(bind_trace)
                prior = explicit_targets.get(nr, set())
                if (is_internal and "default_internal" in bind_trace and len(prior) == 1
                        and re.search(r"\b(?:citado|mencionado|referido)\s+$", before, re.I)):
                    ref_norm = next(iter(prior))
                    ref_internal = ref_norm == norm.norm_id
                    ref_in_scope = ref_internal or norm_base(ref_norm) in in_scope_bases or ref_norm in (in_scope_norms or set())
                if (
                    ref_internal
                    and nr not in host_articles
                    and re.search(
                        r"\b(?:referid[oa]|mencionad[oa]|citad[oa]|precitad[oa]|antedich[oa]|aludid[oa])\s+$",
                        before[-25:],
                        re.I,
                    )
                    and (LEADING_NORM_RE.search(plain[: m.start()]) or norm.norm_id.startswith("decretos/"))
                ):
                    ref_norm, ref_internal, ref_in_scope = "<anaphoric>", False, False
                elif (
                    ref_norm == "codigo-penal/9155-1933"
                    and nr.isdigit()
                    and int(nr) > 366
                    and (norm.anio or 9999) <= 1933
                ):
                    # Pre-1934 norms citing arts. > 366 refer to the 1889 Penal Code (CP 1933 ends at art. 366).
                    ref_norm, ref_internal, ref_in_scope = "codigo-penal-1889", False, False
                if (
                    ref_internal
                    and "default_internal" in bind_trace
                    and norm.regulated_norm_id
                    and (reg_cites_law or (decree_mentions_law and nr.isdigit() and int(nr) > max_host_art))
                    and nr not in host_articles
                    and nr in regulated_articles
                    and _regulated_law_context(plain, m.start(), after, norm.regulated_norm_id)
                ):
                    # Bare "artículo N" in a regulatory decree that has no article N, inside an article that
                    # speaks of the law it regulates: N is that law's article (Decreto 335/990 art. 2 ->
                    # Ley 16.060). Existing decree articles keep their self-citation.
                    ref_norm, ref_internal = norm.regulated_norm_id, False
                    ref_in_scope = (norm_base(ref_norm) in in_scope_bases) or (ref_norm in (in_scope_norms or set()))
                if ref_internal and "default_internal" in bind_trace and nr not in host_articles:
                    amended = _amended_owner(amendments, nr, plain[:m.start()], tail, norm, local_known)
                    if (len(amendments) == 1 and nr in next(iter(amendments.values()))
                            and re.search(r"\bpresente ley a excepción de los $", before, re.I)):
                        amended = next(iter(amendments))
                    # A local addition to a code can contain a captioned article of that code.
                    if re.search(r"Capítulo [IVX]+ $", before, re.I) and re.match(r" \([^()]+\)", tail):
                        targets = {t for t, _ in map(parse_impo_href, re.findall(
                            r"""href=["']([^"']+)["']""", node.raw_notes or ""
                        )) if t and t.startswith("codigo-")}
                        if len(targets) == 1 and re.search(r"agregó a:", node.raw_notes, re.I):
                            amended = targets.pop()
                    if amended:
                        ref_norm, ref_internal = amended, False
                        ref_in_scope = norm_base(amended) in in_scope_bases or amended in (in_scope_norms or set())
                        rule = "amendment_note"
                    elif len(prior) == 1 and norm.norm_id not in prior and (
                        re.match(r"\s*numeral \d+", tail, re.I)
                        or re.search(r"\b(?:numeral \d+[º°]?|literales [A-Z][^.;]{0,20}) del $", before, re.I)
                        or re.search(r"\b(?:a que se refiere el|beneficio establecido en el) $", before, re.I)
                    ):
                        ref_norm, ref_internal = next(iter(prior)), False
                        ref_in_scope = norm_base(ref_norm) in in_scope_bases or ref_norm in (in_scope_norms or set())
                        rule = "repeated_qualified_article"
                    elif norm.regulated_norm_id and nr in regulated_articles and (
                        (regulation and regulation[1] == nr and not _NORM_WORD_RE.search(tail[:35]))
                        or (re.search(r"literales [^.;]{1,25} del $", before, re.I) and
                            any(_mentions_regulated_law(t[0], norm.regulated_norm_id) for t in
                                re.finditer(r"artículo " + re.escape(nr) + r"[º°]? de la Ley (?:N[º°] )?[\d.]+", plain, re.I)))
                    ):
                        ref_norm, ref_internal = norm.regulated_norm_id, False
                        ref_in_scope = norm_base(ref_norm) in in_scope_bases or ref_norm in (in_scope_norms or set())
                        rule = "regulated_article"
                    if ref_internal and context:
                        inferred = _corroborated_owner(context, norm, amendments, nr, plain, m.start(), law_index)
                        if inferred:
                            ref_norm, ref_internal = inferred, False
                            ref_in_scope = norm_base(inferred) in in_scope_bases or inferred in (in_scope_norms or set())
                            rule = "corroborated_owner"
                rw = (reworded_into or {}).get(ref_norm)
                if (
                    rw
                    and nr not in local_known.get(ref_norm, set())
                    and nr in local_known.get(rw, set())
                ):
                    ref_norm, ref_internal = rw, rw == norm.norm_id
                    ref_in_scope = ref_internal or (norm_base(rw) in in_scope_bases) or (rw in (in_scope_norms or set()))
                # Deduplicate when a decimal paragraph range like `203.1 a 203.3` collapses to single article `203`
                if "." in raw_nr and "-" not in nr and nr in seen_collapsed:
                    continue
                if "." in raw_nr and "-" not in nr:
                    seen_collapsed.append(nr)
                ref = ProseRef(
                    src_idx=node.index,
                    src_nr=node.nr,
                    target_norm_id=ref_norm,
                    target_kind="articulo",
                    target_nr=nr,
                    snippet=snippet,
                    is_internal=ref_internal,
                    in_scope=ref_in_scope,
                    rule=(enum_rule if "list_header" in bind_trace and enum_rule else rule),
                )
                if ref_internal:
                    res.internal_refs.append(ref)
                elif ref_in_scope:
                    res.external_refs.append(ref)
                else:
                    res.external_out_of_scope.append(ref)

        # Structural division chains (Sección / Capítulo with optional enclosing Libro/Título/Capítulo)
        for m in DIV_CHAIN_RE.finditer(plain):
            if (0 <= resources < m.start() and m.group(0).startswith("CAPITULO ")
                    and re.search(r"(?:RESUMEN DE RECURSOS|\d) $", plain[:m.start()])):
                continue
            # Headings may be chained ("TITULO VII CAPÍTULO I"), so test every offset the match covers
            if any(m.start() <= h < m.end() for h in emb_heads):
                res.embedded_mentions.append((node.index, node.nr, m.group(0)))
                continue
            # Skip quoted replacement headings like `"CAPÍTULO II - DEL RÉGIMEN..."` inside amending text
            if m.start() > 0 and plain[m.start() - 1] == '"' and re.match(r"^\s*[-–—]", plain[m.end() : m.end() + 6]):
                continue
            # Skip civil-service staffing table titles ("Jefe de Sección 16", "Jefes de Sección C", "Jefe de Sección 01.01.2011")
            if re.search(r"\bjefes?\s+de\s+$", plain[max(0, m.start() - 15) : m.start()], re.I):
                continue
            # Skip military/police staff department names ("Sección 1- Personal", "Sección 3 Operaciones")
            if re.match(r"^\s*[-–—]?\s*(?:Personal|Informaci[oó]n|Operaciones|Log[íi]stica)\b", plain[m.end() : m.end() + 25], re.I):
                continue
            # Skip military rank abbreviation "Cap." (Capitán) in promotion/quota tables ("May. 40 20 Cap. 50 25 Tte. 1°")
            if (
                re.match(r"^Cap\.\s*\d", m.group(0))
                and re.search(r"\b(?:May|Tte|Cnel|Alf)\.", plain[max(0, m.start() - 25) : min(len(plain), m.end() + 25)])
            ):
                continue
            # Skip decimal sub-chapters/sections of external manuals or loan contracts ("Capítulo 1.4", "Sección 3.02")
            if re.match(r"^\.\d{1,2}\b", plain[m.end() : m.end() + 6]):
                continue
            # Skip staffing allocation sections ("2 a la Sección B; 1 a la Sección C") and registry offices ("Sección Unica de Promesas...")
            if (
                re.search(r"\b\d+\s+a\s+(?:la\s+)?$", plain[max(0, m.start() - 12) : m.start()], re.I)
                or re.match(r"^\s*de\s+Promesas\s+de\s+Enajenaci[oó]n\b", plain[m.end() : m.end() + 35], re.I)
            ):
                continue
            # Skip budget summary table lines ("Total del Capítulo I...... $", "CAPITULO I OBRAS DE ARQUITECTURA", "CAPITULO I A 1 - Impuestos ... ...")
            if (
                re.search(r"\bTotal\s+del\s+$", plain[max(0, m.start() - 12) : m.start()], re.I)
                or re.match(r"^\s*(?:\.{4,}\s*[\$\"]|\s*(?:OBRAS\s+DE|VIVIENDAS\s+ECONOMICAS|AEROPUERTOS)\b)", plain[m.end() : m.end() + 50])
                or bool(re.search(r"\.{5,}", plain[m.end() : m.end() + 80]))
            ):
                continue
            targets = _parse_division_chain(m.group(1))
            if not targets:
                continue
            before = _clause_before(plain, m.start())
            after = _clause_after(plain, m.end())
            # Skip Mercosur NCM customs tariff chapters ("Capítulos 61 y 62 y las Posiciones 4203.10", "capítulo 87 de la NCM"),
            # but only when the tariff nomenclature qualifies this division (P2, PLAN_CIERRE_CORPUS)
            if _ncm_qualifies(after):
                continue
            # Skip the division's own heading title to reach the norm it belongs to:
            # "Capítulo IV - DE LAS FALTAS CONTRA LA INTEGRIDAD FÍSICA del Código Penal",
            # "(... Secciones I y II del Libro I -Del Procedimiento Administrativo en General) del Decreto N° 500/991"
            after = _skip_division_title(after, before)
            after_sent = _clause_after(plain, m.end(), stop_at_semicolon=False)
            tgt_norm, is_internal, in_scope = _resolve_binding(
                norm.norm_id,
                before,
                after,
                in_scope_bases,
                in_scope_norms,
                law_index,
                regulated_norm_id=norm.regulated_norm_id,
                after_sentence=after_sent,
                after_loose=_clause_after_loose(plain, m.end()),
                host_has_titles=host_has_titles,
                src_years=citation_year_range(norm, node, plain, m.start()),
            )
            snippet = plain[max(0, m.start() - 25) : min(len(plain), m.end() + 45)].strip()
            for div_kind, ord_nr, exp_containers in targets:
                if is_internal and (div_kind, ord_nr) in emb_divs:
                    res.embedded_mentions.append((node.index, node.nr, f"{div_kind} {ord_nr}"))
                    continue
                ref = ProseRef(
                    src_idx=node.index,
                    src_nr=node.nr,
                    target_norm_id=tgt_norm,
                    target_kind=div_kind,
                    target_nr=ord_nr,
                    snippet=snippet,
                    is_internal=is_internal,
                    in_scope=in_scope,
                    explicit_containers=exp_containers,
                )
                if is_internal:
                    res.internal_refs.append(ref)
                elif in_scope:
                    res.external_refs.append(ref)
                else:
                    res.external_out_of_scope.append(ref)

    return res
