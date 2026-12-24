import UyLaw.Basic

/-!
# UyLaw.Examples

A small hand-written toy corpus that exercises every checker in
`UyLaw.Basic` through the kernel (`by decide +kernel`). The norms here are
invented (`toy/...` ids); they do not describe real Uruguayan law. Real data
arrives in Phase 1 under `UyLaw/D/` and `UyLaw/C/`.
-/

namespace UyLaw.Examples

open UyLaw

/-- Toy norm A: one section holding articles 1–5; article 4 is repealed;
article 5 is labelled `"5-BIS"`.

LSB-first heap codes produced by `T.ofList` (document-order midpoint split):
* `4` = sección `"I"` (parent `0`)
* `2` = artículo `"1"` (parent `4`)
* `6` = artículo `"2"` (parent `4`)
* `1` = artículo `"3"` (parent `4`)
* `5` = artículo `"4"` (parent `4`, repealed)
* `3` = artículo `"5-BIS"` (parent `4`) -/
def toyA : T Node := T.ofList [
  { kind := "seccion",  nr := "I",     parent := 0, live := true,  subs := "" },
  { kind := "articulo", nr := "1",     parent := 4, live := true,  subs := "" },
  { kind := "articulo", nr := "2",     parent := 4, live := true,  subs := "1° 2°" },
  { kind := "articulo", nr := "3",     parent := 4, live := true,  subs := "" },
  { kind := "articulo", nr := "4",     parent := 4, live := false, subs := "" },
  { kind := "articulo", nr := "5-BIS", parent := 4, live := true,  subs := "A B" }
]

/-- Toy norm B: a two-article law.
LSB-first heap codes: `2` = art. 1, `1` = art. 2 (repealed). -/
def toyB : T Node := T.ofList [
  { kind := "articulo", nr := "1", parent := 0, live := true,  subs := "" },
  { kind := "articulo", nr := "2", parent := 0, live := false, subs := "" }
]

def normA : Norm :=
  { id := "toy/1-2000", tipo := "ley", nro := "1", anio := 2000,
    nombre := "Norma de prueba A", promulgacion := "2000-01-01", nodes := toyA }

def normB : Norm :=
  { id := "toy/2-2001", tipo := "ley", nro := "2", anio := 2001,
    nombre := "Norma de prueba B", promulgacion := "2001-01-01", nodes := toyB }

/-- Corpus index (`T String` only): code `2` = `"toy/1-2000"`, code `1` = `"toy/2-2001"`. -/
def idx : Index := T.ofList ["toy/1-2000", "toy/2-2001"]

/-! ### Tree sanity -/

theorem toyA_size : toyA.size = 6 := by decide +kernel
theorem toyA_get4 : (toyA.get 4).map (·.kind) = some "seccion" := by decide +kernel
theorem toyA_get6 : (toyA.get 6).map (·.nr) = some "2" := by decide +kernel
theorem toyA_get0 : (toyA.get 0).isNone = true := by decide +kernel
theorem toyA_get7 : (toyA.get 7).isNone = true := by decide +kernel

/-! ### Internal references -/

def irefs : List IRef := [
  { src := 2, kind := "articulo", nr := "2",     tgt := 6 },                                 -- ok
  { src := 6, kind := "articulo", nr := "5-BIS", containers := [("seccion", "I")], tgt := 3 }, -- ok (with container)
  { src := 6, kind := "seccion",  nr := "I",     tgt := 4 },                                 -- ok (container citation)
  { src := 1, kind := "articulo", nr := "4",     tgt := 5 },                                 -- resolves, but repealed
  { src := 3, kind := "articulo", nr := "9",     tgt := 0 },                                 -- art. 9 does not exist
  { src := 3, kind := "articulo", nr := "2",     tgt := 1 }                                  -- generator gave a wrong code
]

theorem toyA_intFaults :
    intFaults toyA irefs =
      [{ src := 3, kind := "articulo", nr := "9" },
       { src := 3, kind := "articulo", nr := "2" }] := by
  decide +kernel

/-- Only the first fault is a genuinely missing article; the second is a bad
code, which `absent` exposes (art. 2 exists elsewhere in the tree). -/
theorem toyA_intFaults_absent :
    (intFaults toyA irefs).map (fun f => absent toyA f.kind f.nr) = [true, false] := by
  decide +kernel

theorem toyA_intDerogated :
    intDerogated toyA irefs = [{ src := 1, kind := "articulo", nr := "4" }] := by
  decide +kernel

/-! ### External references -/

def erefs : List ERef := [
  { src := 2, normPos := 1, normId := "toy/2-2001", tgtNorm := normB, kind := "articulo", nr := "1", tgt := 2 }, -- ok
  { src := 2, normPos := 1, normId := "toy/2-2001", tgtNorm := normB },                                          -- ok (whole-norm link)
  { src := 2, normPos := 1, normId := "toy/2-2001", tgtNorm := normB, kind := "articulo", nr := "2", tgt := 1 }, -- repealed
  { src := 6, normPos := 1, normId := "toy/2-2001", tgtNorm := normB, kind := "articulo", nr := "7", tgt := 0 }, -- no art. 7
  { src := 6, normPos := 0, normId := "toy/9-2009", tgtNorm := Norm.absent, kind := "articulo", nr := "1", tgt := 0 } -- no such norm
]

theorem toyA_extSrcFaults :
    extSrcFaults toyA erefs = [] := by
  decide +kernel

theorem idx_extNormFaults :
    extNormFaults idx erefs =
      [{ src := 6, normId := "toy/9-2009" }] := by
  decide +kernel

theorem idx_extNormFaults_absent :
    (extNormFaults idx erefs).all (fun f => normAbsent idx f.normId) = true := by
  decide +kernel

theorem idx_extNodeFaults :
    extNodeFaults idx erefs =
      [{ src := 6, normId := "toy/2-2001", kind := "articulo", nr := "7" }] := by
  decide +kernel

theorem idx_extNodeFaults_absent :
    (extNodeFaults idx erefs).all (fun f => absent toyB f.kind f.nr) = true := by
  decide +kernel

theorem idx_extDerogated :
    extDerogated idx erefs =
      [{ src := 2, normId := "toy/2-2001", kind := "articulo", nr := "2" }] := by
  decide +kernel

end UyLaw.Examples
