/-!
# UyLaw.Basic

Hand-written core types and decidable checkers for the Uruguayan law corpus.

Everything here is plain core Lean 4 (no Mathlib, no external dependencies) and
is designed so the Lean kernel can evaluate it directly with `by decide +kernel`:

* all recursion is structural (no well-founded recursion);
* lookups go through a balanced binary tree addressed by **LSB-first heap codes**
  (`0` = invalid / unresolved, `1` = root, even `c > 1` goes left with `c / 2`,
  odd `c > 1` goes right with `c / 2`), taking `O(log n)` kernel steps with zero
  intermediate list allocations and no fuel parameter;
* the corpus `Index` stores only canonical norm IDs (`T String`), never full
  `Norm` trees. Each `ERef` carries a direct reference to its target `Norm`
  (imported from that norm's own data shard under `UyLaw/D/`), so a check shard
  under `UyLaw/C/` never loads the entire corpus into memory.

See `docs/MODEL.md` for the modeling assumptions behind these definitions.
-/

namespace UyLaw

/-! ## Balanced binary tree addressed by LSB-first heap codes -/

/-- A binary tree. Generated data modules emit balanced trees in document order
(in-order) as literal `.node` / `.leaf` terms. -/
inductive T (α : Type) where
  | leaf : T α
  | node : T α → α → T α → T α
  deriving Repr

namespace T

/-- Look up LSB-first heap code `c` (`0` = invalid, `1` = root, even `c > 1`
descends left with `c / 2`, odd `c > 1` descends right with `c / 2`).
Structurally recursive on `t`: `O(log n)` kernel steps, zero list allocation. -/
def get {α : Type} : T α → Nat → Option α
  | leaf, _ => none
  | node l x r, c =>
    if c == 0 then none
    else if c == 1 then some x
    else if c % 2 == 0 then get l (c / 2)
    else get r (c / 2)

/-- Does any element satisfy `p`? Full scan, used to prove genuine absence of a
fault target (distinguishing missing targets from generator code bugs). -/
def any {α : Type} (p : α → Bool) : T α → Bool
  | leaf => false
  | node l x r => p x || any p l || any p r

/-- Number of elements satisfying `p`. Full scan, used to prove that an
unresolved citation has more than one candidate target. -/
def count {α : Type} (p : α → Bool) : T α → Nat
  | leaf => 0
  | node l x r => count p l + (if p x then 1 else 0) + count p r

/-- Number of elements in the tree. -/
def size {α : Type} : T α → Nat
  | leaf => 0
  | node l _ r => size l + 1 + size r

/-- Build a balanced binary tree in document order (midpoint at root), matching
the Python generator's tree layout. Used by hand-written examples and tests;
generated data modules emit literal `.node` / `.leaf` terms directly. -/
def ofList {α : Type} (xs : List α) : T α :=
  go xs.length xs
where
  go : Nat → List α → T α
    | 0, _ => leaf
    | _, [] => leaf
    | fuel + 1, ys =>
      let m := ys.length / 2
      match ys.drop m with
      | [] => leaf
      | x :: right => node (go fuel (ys.take m)) x (go fuel right)

end T

/-! ## Norm structure -/

/-- One structural unit of a norm: a book, section, title, chapter, article, or
transitional provision. -/
structure Node where
  /-- `"libro"`, `"seccion"`, `"titulo"`, `"capitulo"`, `"articulo"`,
  `"disposicion"`, or `"encabezado"` (unrecognized heading). -/
  kind   : String
  /-- Label as normalized from IMPO: `"1"`, `"168"`, `"14-BIS"`, `"A"`, `"Z''"`. -/
  nr     : String
  /-- LSB-first heap code of the enclosing structural container (`0` = norm root). -/
  parent : Nat
  /-- `false` when IMPO marks the unit as expressly repealed (`Derogado/s por:`). -/
  live   : Bool
  /-- Compact list of incisos / numerales / literales, e.g. `"1° 2° A B"`. -/
  subs   : String
  deriving Repr, DecidableEq

/-- A norm (constitution, code, law, decree-law, decree). -/
structure Norm where
  /-- Canonical IMPO path after `/bases/`, e.g. `"leyes/19889-2020"`. -/
  id           : String
  /-- `"constitucion"`, `"codigo"`, `"ley"`, `"decreto-ley"`, `"decreto"`. -/
  tipo         : String
  nro          : String
  anio         : Nat
  nombre       : String
  promulgacion : String
  nodes        : T Node
  deriving Repr

/-- Stand-in target norm for an external reference whose norm is not in the
corpus index. Its empty `id` ensures `normOk` is always `false`. -/
def Norm.absent : Norm :=
  { id := "", tipo := "", nro := "", anio := 0, nombre := "", promulgacion := "", nodes := .leaf }

/-- Does code `c` address an existing node of `t`? -/
def validNode (t : T Node) (c : Nat) : Bool :=
  (t.get c).isSome

/-- Does the ancestor chain starting at `c` contain every `(kind, nr)` container
in `containers` (nearest enclosing container first) as a subsequence?
`fuel` bounds walk depth (typically `32`). Reduces in one step when
`containers = []`. -/
def inContainers (t : T Node) : Nat → List (String × String) → Nat → Bool
  | _, [], _ => true
  | 0, _ :: _, _ => false
  | fuel + 1, (k, n) :: rest, c =>
    match t.get c with
    | none => false
    | some x =>
      if x.kind == k && x.nr == n then inContainers t fuel rest x.parent
      else inContainers t fuel ((k, n) :: rest) x.parent

/-- Does code `c` address a node of kind `kind` and label `nr` inside
`containers`? This is the `O(log n)` fast path: the generator supplies `c` and
the kernel verifies it. -/
def hits (t : T Node) (kind nr : String) (containers : List (String × String)) (c : Nat) : Bool :=
  match t.get c with
  | some n => n.kind == kind && n.nr == nr && inContainers t 32 containers n.parent
  | none => false

/-- Is the node at code `c` repealed (`live = false`)? -/
def dead (t : T Node) (c : Nat) : Bool :=
  match t.get c with
  | some n => !n.live
  | none => false

/-- No node of `t` has `(kind, nr)` inside `containers` (full scan). Used to
prove that a reported fault is genuinely missing rather than a bad generator
heap code. -/
def absent (t : T Node) (kind nr : String) (containers : List (String × String) := []) : Bool :=
  !t.any (fun n => n.kind == kind && n.nr == nr && inContainers t 32 containers n.parent)

/-- Number of nodes of `t` with `(kind, nr)` inside `containers` (full scan).
A reported fault with `matchCount ≥ 2` is ambiguous rather than missing: the
cited unit exists more than once and the citation does not say which. -/
def matchCount (t : T Node) (kind nr : String) (containers : List (String × String) := []) : Nat :=
  t.count (fun n => n.kind == kind && n.nr == nr && inContainers t 32 containers n.parent)

/-- Kernel-checkable status of a reported fault: genuinely absent
(`matchCount = 0`) or ambiguous (`matchCount ≥ 2`). -/
def missingOrAmbiguous (t : T Node) (kind nr : String) (containers : List (String × String) := []) (ambiguous : Bool) : Bool :=
  if ambiguous then decide (2 ≤ matchCount t kind nr containers) else absent t kind nr containers

/-! ## Internal references (same norm) -/

/-- A reference from node `src` to unit `(kind, nr)` (optionally disambiguated
by enclosing `containers`, nearest first) in the same norm, resolved by the
generator to code `tgt` (`0` = unresolved). -/
structure IRef where
  src        : Nat
  kind       : String
  nr         : String
  containers : List (String × String) := []
  tgt        : Nat
  deriving Repr, DecidableEq

/-- Compact record for a failing or repealed internal reference. -/
structure IntFault where
  src        : Nat
  kind       : String
  nr         : String
  containers : List (String × String) := []
  deriving Repr, DecidableEq

/-- Internal references whose source node does not exist or whose target fails
to hit. -/
def intFaults (t : T Node) (rs : List IRef) : List IntFault :=
  rs.filterMap fun r =>
    if validNode t r.src && hits t r.kind r.nr r.containers r.tgt then none
    else some { src := r.src, kind := r.kind, nr := r.nr, containers := r.containers }

/-- Internal references that resolve, but to a repealed (`live = false`) unit. -/
def intDerogated (t : T Node) (rs : List IRef) : List IntFault :=
  rs.filterMap fun r =>
    if validNode t r.src && hits t r.kind r.nr r.containers r.tgt && dead t r.tgt then
      some { src := r.src, kind := r.kind, nr := r.nr, containers := r.containers }
    else none

/-! ## External references (to another norm) -/

/-- The corpus index: every canonical `NormId` in the corpus, stored as a
balanced tree of strings (`T String`, never `T Norm`) so check shards stay
memory-bounded at full corpus scale. -/
abbrev Index := T String

/-- An external reference from node `src` of the citing norm to norm `normId`.
* `normPos`: LSB-first heap code of `normId` in `Index` (`0` = not in corpus).
* `tgtNorm`: the target `Norm` imported from its data shard, or `Norm.absent`.
* `kind`, `nr`, `containers`, `tgt`: target unit inside `tgtNorm`. When
  `nr = ""`, the reference targets the whole norm rather than a specific unit. -/
structure ERef where
  src        : Nat
  normPos    : Nat
  normId     : String
  tgtNorm    : Norm
  kind       : String := ""
  nr         : String := ""
  containers : List (String × String) := []
  tgt        : Nat := 0
  deriving Repr

/-- Compact record for an external reference whose target norm is missing from
the corpus index (or whose citing source node is invalid). -/
structure ExtNormFault where
  src    : Nat
  normId : String
  deriving Repr, DecidableEq

/-- Compact record for an external reference targeting a missing or repealed
unit inside an in-corpus norm. -/
structure ExtNodeFault where
  src        : Nat
  normId     : String
  kind       : String
  nr         : String
  containers : List (String × String) := []
  deriving Repr, DecidableEq

/-- Does `r.normPos` address `r.normId` in `idx`, and does `r.tgtNorm` match
`r.normId`? -/
def normOk (idx : Index) (r : ERef) : Bool :=
  match idx.get r.normPos with
  | some id => id == r.normId && r.tgtNorm.id == r.normId
  | none => false

/-- External references whose citing `src` code does not exist in the host norm
`srcTree`. Always empty unless the generator emitted a bad source code. -/
def extSrcFaults (srcTree : T Node) (rs : List ERef) : List ExtNormFault :=
  rs.filterMap fun r =>
    if validNode srcTree r.src then none
    else some { src := r.src, normId := r.normId }

/-- External references whose target norm is not in the corpus index (or whose
index position / `tgtNorm` does not match `normId`). -/
def extNormFaults (idx : Index) (rs : List ERef) : List ExtNormFault :=
  rs.filterMap fun r =>
    if normOk idx r then none
    else some { src := r.src, normId := r.normId }

/-- External references whose target norm is in the index, that cite a specific
unit (`nr ≠ ""`), and whose cited unit does not resolve in `tgtNorm`.
Whole-norm references (`nr = ""`) are checked by `extNormFaults` only. -/
def extNodeFaults (idx : Index) (rs : List ERef) : List ExtNodeFault :=
  rs.filterMap fun r =>
    if normOk idx r && r.nr != "" && !hits r.tgtNorm.nodes r.kind r.nr r.containers r.tgt then
      some { src := r.src, normId := r.normId, kind := r.kind, nr := r.nr, containers := r.containers }
    else none

/-- External references that resolve to a specific unit in `tgtNorm`, where
that unit is repealed (`live = false`). -/
def extDerogated (idx : Index) (rs : List ERef) : List ExtNodeFault :=
  rs.filterMap fun r =>
    if normOk idx r && r.nr != "" && hits r.tgtNorm.nodes r.kind r.nr r.containers r.tgt && dead r.tgtNorm.nodes r.tgt then
      some { src := r.src, normId := r.normId, kind := r.kind, nr := r.nr, containers := r.containers }
    else none

/-- No norm in the index has id `id` (full scan). Used to prove that an
`ExtNormFault` is genuinely absent from the corpus index. -/
def normAbsent (idx : Index) (id : String) : Bool :=
  !idx.any (fun s => s == id)

end UyLaw
