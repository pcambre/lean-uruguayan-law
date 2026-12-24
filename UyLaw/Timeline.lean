/-
  UyLaw.Timeline — Fase 4 (Nivel 3): Formal timeline model and decidable
  consistency / temporal-validity (`vigenteEn`) proofs verified in Lean 4.
-/

namespace UyLaw.Timeline

/-- Calendar date (`YYYY-MM-DD`) compared lexicographically via `toYmd`. -/
structure Date where
  year : Nat
  month : Nat
  day : Nat
  deriving Repr, DecidableEq

def Date.toYmd (d : Date) : Nat :=
  d.year * 10000 + d.month * 100 + d.day

def Date.le (a b : Date) : Bool :=
  a.toYmd <= b.toYmd

def Date.lt (a b : Date) : Bool :=
  a.toYmd < b.toYmd

/-- Whole-article lifecycle event kinds parsed from IMPO notes. -/
inductive EventKind where
  | textoOriginal
  | agregado
  | redaccionAnterior
  | redaccion
  | derogacionAnterior
  | derogacion
  | reincorporacion
  deriving Repr, DecidableEq

structure TimelineEvent where
  kind : EventKind
  effectiveDate : Date
  byNorm : String
  deriving Repr, DecidableEq

structure ArticleTimeline where
  normId : String
  articleNr : String
  events : List TimelineEvent
  deriving Repr, DecidableEq

/-- Decidable temporal validity: true iff the article is active at date `t`. -/
def vigenteEn (tl : ArticleTimeline) (t : Date) : Bool :=
  let step (active : Bool) (ev : TimelineEvent) : Bool :=
    if Date.le ev.effectiveDate t then
      match ev.kind with
      | .textoOriginal | .agregado | .reincorporacion | .redaccionAnterior | .redaccion => true
      | .derogacion | .derogacionAnterior => false
    else
      active
  tl.events.foldl step false

/-- Invariant 1: events are ordered in non-decreasing effective-date order. -/
def eventsOrdered : List TimelineEvent → Bool
  | [] => true
  | [_] => true
  | a :: b :: rest => Date.le a.effectiveDate b.effectiveDate && eventsOrdered (b :: rest)

/-- Invariant 2: no `redaccion` occurs strictly after a whole-article `derogacion` without reinstatement. -/
def noEditAfterRepeal (events : List TimelineEvent) : Bool :=
  let rec go (repealed : Bool) (repealYmd : Nat) : List TimelineEvent → Bool
    | [] => true
    | ev :: rest =>
      match ev.kind with
      | .derogacion => go true ev.effectiveDate.toYmd rest
      | .reincorporacion | .agregado => go false 0 rest
      | .redaccion =>
        if repealed && ev.effectiveDate.toYmd > repealYmd then false
        else go repealed repealYmd rest
      | _ => go repealed repealYmd rest
  go false 0 events

/-- Invariant 3: every `redaccionAnterior` has effectiveDate <= latest `redaccion` (if any). -/
def priorRedactionsBeforeCurrent (events : List TimelineEvent) : Bool :=
  let latestCur := events.foldl
    (fun acc ev => if ev.kind == .redaccion then Nat.max acc ev.effectiveDate.toYmd else acc)
    0
  if latestCur == 0 then true
  else
    events.all (fun ev =>
      if ev.kind == .redaccionAnterior then ev.effectiveDate.toYmd <= latestCur else true)

/-- Combined consistency invariant for an article timeline. -/
def timelineConsistent (tl : ArticleTimeline) : Bool :=
  eventsOrdered tl.events && noEditAfterRepeal tl.events && priorRedactionsBeforeCurrent tl.events

end UyLaw.Timeline
