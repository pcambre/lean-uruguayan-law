import UyLaw.Basic

/-!
# UyLaw.Subdivisions — Phase 4 Subdivision-Level Reference Checking

Extends `UyLaw.Basic`'s article/division checks down to `inciso` (top-level
prose paragraph position), `numeral`, and `literal` targets.

Each `ArticleSubs` entry records, for a live article node:
- `incisoCount`: count of top-level prose paragraphs (excluding numeral/literal
  list items and standalone parenthetical rubrics)
- `numerals`: declared line-start numeral labels (e.g. `"1"`, `"2"`, ..., `"26"`)
- `literals`: declared line-start literal labels (e.g. `"A"`, `"B"`, ...)

`checkSub` explicitly distinguishes exact prose incisos (`.exactInciso`) from
the Uruguayan drafting convention where `"inciso N"` cites a numbered clause
`Nº)` (`.incisoAsNumeral`, e.g. Constitution Art. 31 citing *"inciso 17 del
artículo 168"*). Both `subFaults` and `subNumeralAliases` are decidable in the
Lean kernel via `by decide +kernel`, so numeral-alias resolutions are explicitly
certified and never silently hidden.
-/

namespace UyLaw

/-- Kind of intra-article subdivision target. -/
inductive SubKind where
  | inciso   -- 1-based paragraph index (e.g. `inciso 17`, `inciso primero`)
  | numeral  -- numbered item (e.g. `numeral 9º)`, `numeral 20)`)
  | literalInNumeral -- scoped label, e.g. "II:C"
  | literalInInciso -- scoped label, e.g. "3:A"
  | literal  -- lettered item (e.g. `literal A)`, `literal c)`)
  deriving DecidableEq, Repr

/-- Exact classification of a subdivision resolution check. -/
inductive SubMatch where
  | exactInciso      -- `1 ≤ idx ≤ incisoCount` (strict top-level prose paragraph)
  | incisoAsNumeral  -- Uruguayan convention: `"inciso N"` targeting declared numeral `N`
  | incisoAsLiteral
  | numeralAsLiteral
  | exactNumeral     -- `lbl ∈ numerals`
  | exactLiteralInNumeral
  | exactLiteralInInciso
  | exactLiteral     -- `lbl ∈ literals`
  | missing
  deriving DecidableEq, Repr

/-- Parsed subdivision metadata for a single article node. -/
structure ArticleSubs where
  normId      : String
  artNr       : String
  incisoCount : Nat
  numerals    : List String
  literals    : List String
  literalsByInciso : List String  -- "inciso:literal" pairs
  literalsByNumeral : List String  -- "numeral:literal" pairs
  deriving DecidableEq, Repr

/-- A single prose reference targeting a subdivision inside an article. -/
structure SubRef where
  srcNorm  : String
  srcNr    : String
  tgtNorm  : String
  tgtNr    : String
  subKind  : SubKind
  subLabel : String   -- canonical: `"1"`, `"17"`, `"A"` (for inciso, decimal 1-based index)
  tgtPos   : Nat      -- LSB-first heap code into `T ArticleSubs` (0 = unresolved)
  deriving DecidableEq, Repr

/-- A reported subdivision fault or explicit numeral-alias record. -/
structure SubFault where
  srcNorm  : String
  srcNr    : String
  tgtNorm  : String
  tgtNr    : String
  subKind  : SubKind
  subLabel : String
  deriving DecidableEq, Repr

/-- Parse a decimal `Nat` string (returns `0` if non-numeric). -/
def parseNatSimple (s : String) : Nat :=
  s.toList.foldl (fun acc ch =>
    if '0' ≤ ch && ch ≤ '9' then acc * 10 + (ch.toNat - '0'.toNat) else 0) 0

/-- Classify how `ArticleSubs` satisfies (or fails) a subdivision target. -/
def checkSub (a : ArticleSubs) (k : SubKind) (lbl : String) : SubMatch :=
  match k with
  | .inciso =>
      let idx := parseNatSimple lbl
      if decide (idx ≥ 1 ∧ idx ≤ a.incisoCount) then .exactInciso
      else if a.literals.contains lbl then .incisoAsLiteral
      else if a.numerals.contains lbl then .incisoAsNumeral
      else .missing
  | .numeral =>
      if a.numerals.contains lbl then .exactNumeral
      else if a.literals.contains lbl then .numeralAsLiteral
      else .missing
  | .literalInNumeral =>
      if a.literalsByNumeral.contains lbl then .exactLiteralInNumeral else .missing
  | .literalInInciso =>
      if a.literalsByInciso.contains lbl then .exactLiteralInInciso else .missing
  | .literal =>
      if a.literals.contains lbl then .exactLiteral else .missing

/-- Check whether `ArticleSubs` satisfies a subdivision target (strict match or
    explicit `incisoAsNumeral` convention). -/
def hasSub (a : ArticleSubs) (k : SubKind) (lbl : String) : Bool :=
  checkSub a k lbl != .missing

/-- Classify a `SubRef` against `tree`. -/
def resolveSub (tree : T ArticleSubs) (r : SubRef) : SubMatch :=
  match tree.get r.tgtPos with
  | some a =>
      if a.normId == r.tgtNorm && a.artNr == r.tgtNr then
        checkSub a r.subKind r.subLabel
      else .missing
  | none => .missing

/-- Does `SubRef` resolve cleanly in `tree`? -/
def subHits (tree : T ArticleSubs) (r : SubRef) : Bool :=
  resolveSub tree r != .missing

/-- Filter `refs` to those failing `subHits` (kernel-decidable via `decide +kernel`). -/
def subFaults (tree : T ArticleSubs) (refs : List SubRef) : List SubFault :=
  refs.filterMap fun r =>
    match resolveSub tree r with
    | .missing => some ⟨r.srcNorm, r.srcNr, r.tgtNorm, r.tgtNr, r.subKind, r.subLabel⟩
    | _        => none

/-- Every listed fault is genuine: no article in `tree` with the cited norm
and number has the cited subdivision (full scan, independent of `tgtPos`).
The generator applies it to the proved fault list in chunks of 16 faults, one
theorem per chunk, which keeps the kernel's memory bounded. -/
def subFaultsAbsentIn (tree : T ArticleSubs) (faults : List SubFault) : Bool :=
  faults.all fun f =>
    !tree.any (fun a => a.artNr == f.tgtNr && a.normId == f.tgtNorm && checkSub a f.subKind f.subLabel != .missing)

/-- `subFaultsAbsentIn` applied to the whole fault list of `refs`. -/
def subFaultsAbsent (tree : T ArticleSubs) (refs : List SubRef) : Bool :=
  subFaultsAbsentIn tree (subFaults tree refs)

/-- Filter `refs` to every `"inciso N"` resolved via the Uruguayan `incisoAsNumeral`
    convention (kernel-decidable via `decide +kernel` for explicit auditability). -/
def subNumeralAliases (tree : T ArticleSubs) (refs : List SubRef) : List SubFault :=
  refs.filterMap fun r =>
    match resolveSub tree r with
    | .incisoAsNumeral => some ⟨r.srcNorm, r.srcNr, r.tgtNorm, r.tgtNr, r.subKind, r.subLabel⟩
    | _                => none

/-- Preserve the wording of lettered inciso and numeral references in the audit. -/
def subLiteralAliases (tree : T ArticleSubs) (refs : List SubRef) : List SubFault :=
  refs.filterMap fun r =>
    match resolveSub tree r with
    | .incisoAsLiteral | .numeralAsLiteral =>
        some ⟨r.srcNorm, r.srcNr, r.tgtNorm, r.tgtNr, r.subKind, r.subLabel⟩
    | _ => none

end UyLaw
