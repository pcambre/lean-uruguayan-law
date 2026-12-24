import Lean.Data.Json
import UyLaw.Rules.Constitution

/-!
# UyLaw.Rules.Cli — Strict Executable JSON CLI for Constitutional Rules (`uylaw-rules`)

Reads a single JSON request from `stdin`, strictly validates every required field,
type, and domain invariant (never silently defaulting missing or mistyped fields),
evaluates the exact core Lean 4 functions in `UyLaw.Rules.Constitution`, and writes
a deterministic JSON response to `stdout`.

Zero Mathlib, zero `sorry`, zero `native_decide`, zero extra dependencies.
-/

open Lean (Json ToJson toJson)
open UyLaw.Rules.Constitution

namespace UyLaw.Rules.Cli

private def hasKey (j : Json) (k : String) : Bool :=
  match j.getObjVal? k with
  | .ok _    => true
  | .error _ => false

private def reqStr (j : Json) (k : String) : Except String String :=
  match j.getObjVal? k with
  | .error _ => .error s!"missing required string field: {k}"
  | .ok v =>
      match v.getStr? with
      | .ok s    => .ok s
      | .error _ => .error s!"field '{k}' must be a string"

private def reqNat (j : Json) (k : String) : Except String Nat :=
  match j.getObjVal? k with
  | .error _ => .error s!"missing required non-negative integer field: {k}"
  | .ok v =>
      match v.getNat? with
      | .ok n    => .ok n
      | .error _ => .error s!"field '{k}' must be a non-negative integer"

private def optNat (j : Json) (k : String) (default : Nat) : Except String Nat :=
  match j.getObjVal? k with
  | .error _ => .ok default
  | .ok Json.null => .ok default
  | .ok v =>
      match v.getNat? with
      | .ok n    => .ok n
      | .error _ => .error s!"field '{k}' must be a non-negative integer"

private def optBool (j : Json) (k : String) (default : Bool) : Except String Bool :=
  match j.getObjVal? k with
  | .error _ => .ok default
  | .ok Json.null => .ok default
  | .ok v =>
      match v.getBool? with
      | .ok b    => .ok b
      | .error _ => .error s!"field '{k}' must be a boolean"

private def reqObj (j : Json) (k : String) : Except String Json :=
  match j.getObjVal? k with
  | .error _ => .error s!"missing required object field: {k}"
  | .ok (Json.obj m) => .ok (Json.obj m)
  | .ok _ => .error s!"field '{k}' must be a JSON object"

private def optObj (j : Json) (k : String) : Except String Json :=
  match j.getObjVal? k with
  | .error _ => .ok (Json.mkObj [])
  | .ok Json.null => .ok (Json.mkObj [])
  | .ok (Json.obj m) => .ok (Json.obj m)
  | .ok _ => .error s!"field '{k}' must be a JSON object"

private def ensure (cond : Bool) (msg : String) : Except String Unit :=
  if cond then .ok () else .error msg

private def parseChamber (s : String) : Except String Chamber :=
  match s with
  | "representantes"  => .ok .representantes
  | "senadores"       => .ok .senadores
  | "asambleaGeneral" => .ok .asambleaGeneral
  | other             => .error s!"unknown chamber: {other}"

private def chamberName : Chamber → String
  | .representantes  => "representantes"
  | .senadores       => "senadores"
  | .asambleaGeneral => "asambleaGeneral"

private def vetoOutcomeName : VetoOutcome → String
  | .enacted                     => "enacted"
  | .enactedBySilence            => "enactedBySilence"
  | .vetoOverridden              => "vetoOverridden"
  | .objectionsAccepted          => "objectionsAccepted"
  | .lapsedUntilNextLegislature  => "lapsedUntilNextLegislature"
  | .notSubjectToExecutiveReview => "notSubjectToExecutiveReview"
  | .pendingExecutiveReview      => "pendingExecutiveReview"

private def scheduleName : PlebisciteSchedule → String
  | .nextElection       => "nextElection"
  | .subsequentElection => "subsequentElection"
  | .specialConvocation => "specialConvocation"

private def evalMajorities (j : Json) : Except String Json := do
  let ch ← parseChamber (← reqStr j "chamber")
  let maxSize := chamberSize ch
  let yes ← reqNat j "yes"
  let total ← optNat j "total" maxSize
  ensure (total ≥ 1) "total must be at least 1"
  ensure (total ≤ maxSize) s!"total ({total}) cannot exceed chamber size ({maxSize})"
  ensure (yes ≤ total) s!"yes ({yes}) cannot exceed total ({total})"
  let thms : List String := match ch with
    | .representantes  => ["deputies_thresholds", "twoThirds_implies_threeFifths", "threeFifths_implies_absoluteMajority"]
    | .senadores       => ["senate_thresholds", "twoThirds_implies_threeFifths", "threeFifths_implies_absoluteMajority"]
    | .asambleaGeneral => ["asamblea_size_eq_sum", "asamblea_thresholds", "absoluteMajority_implies_twoFifths"]
  pure <| Json.mkObj [
    ("ok", toJson true),
    ("op", toJson "majorities"),
    ("chamber", toJson (chamberName ch)),
    ("chamberSize", toJson maxSize),
    ("total", toJson total),
    ("yes", toJson yes),
    ("twoFifths", toJson (twoFifths yes total)),
    ("absoluteMajority", toJson (absoluteMajority yes total)),
    ("threeFifths", toJson (threeFifths yes total)),
    ("twoThirds", toJson (twoThirds yes total)),
    ("articles", toJson (["88", "94", "104", "138", "331"] : List String)),
    ("theorems", toJson thms)
  ]

private def parsePriorRole (j : Json) (age : Nat) : Except String PriorExecutiveRole := do
  if !hasKey j "kind" then
    return .none
  let kind ← reqStr j "kind"
  let yrs ← optNat j "yearsSinceExit" 0
  ensure (yrs ≤ age) s!"priorRole.yearsSinceExit ({yrs}) cannot exceed age ({age})"
  let overYr ← optBool j "actedDefinitiveOverOneYear" false
  let last3m ← optBool j "actedInLastThreeMonths" false
  match kind with
  | "none"                   => .ok .none
  | "formerPresident"        => .ok (.formerPresident yrs)
  | "formerVicePresident"    => .ok (.formerVicePresident yrs overYr last3m)
  | "citizenActingPresident" => .ok (.citizenActingPresident yrs overYr last3m)
  | other                    => .error s!"unknown priorRole.kind: {other}"

private def evalEligibility (j : Json) : Except String Json := do
  let age ← reqNat j "age"
  ensure (age ≤ 130) s!"age ({age}) out of valid range (0..130)"
  let citKind ← reqStr j "citizenship"
  let yrsCarta ← optNat j "yearsSinceCarta" 0
  let grace ← optBool j "bySpecialGrace" false
  let susp ← optBool j "suspended" false
  let isProf ← optBool j "isHigherEdProfessor" false
  let roleJ ← optObj j "priorRole"
  let role ← parsePriorRole roleJ age
  let cit ← match citKind with
    | "natural" => .ok Citizenship.natural
    | "legal" =>
        let y ← reqNat j "yearsSinceCarta"
        ensure (y ≤ age) s!"yearsSinceCarta ({y}) cannot exceed age ({age})"
        .ok (.legal y grace)
    | "nonCitizen" =>
        let _ := yrsCarta
        .ok Citizenship.nonCitizen
    | other => .error s!"unknown citizenship: {other}"
  let p : Person := ⟨age, cit, susp, role⟩
  let exYrs : Nat := match cit with
    | .legal y g => legalExerciseYears y g
    | _          => 0
  let thms : List String := [
    "president_implies_senador",
    "senador_implies_representante",
    "legal_citizen_never_president",
    "suspended_ineligible_all",
    "higher_ed_exempt_from_citizenship",
    "immediate_president_reelection_barred",
    "acting_citizen_three_month_bar",
    "acting_citizen_definitive_vacancy_bar"
  ]
  pure <| Json.mkObj [
    ("ok", toJson true),
    ("op", toJson "eligibility"),
    ("canExerciseCitizenship", toJson (canExerciseCitizenship p)),
    ("legalExerciseYears", toJson exYrs),
    ("canHoldPublicEmployment", toJson (canHoldPublicEmployment p isProf)),
    ("eligibleForRepresentante", toJson (eligibleForRepresentante p)),
    ("eligibleForSenador", toJson (eligibleForSenador p)),
    ("eligibleForPresidente", toJson (eligibleForPresidente p)),
    ("eligibleForVicepresidente", toJson (eligibleForVicepresidente p)),
    ("articles", toJson (["73", "74", "75", "76", "80", "90", "98", "151", "152"] : List String)),
    ("theorems", toJson thms)
  ]

private def evalVeto (j : Json) : Except String Json := do
  let billKind ← match ← reqStr j "billKind" with
    | "ordinaryLaw"       => .ok BillKind.ordinaryLaw
    | "constitutionalLaw" => .ok BillKind.constitutionalLaw
    | other               => .error s!"unknown billKind: {other}"
  let actJ ← reqObj j "action"
  let act ← match ← reqStr actJ "kind" with
    | "promulgate" => .ok VetoAction.promulgate
    | "noAction"   => .ok (.noAction (← reqNat actJ "daysElapsed"))
    | "objections" =>
        let dE ← reqNat actJ "daysElapsed"
        let dA ← reqNat actJ "daysSinceConvocation"
        let rJ ← reqObj actJ "response"
        let resp ← match ← reqStr rJ "kind" with
          | "overrideObjections" =>
              let depP ← reqNat rJ "depPresent"
              let depY ← reqNat rJ "depYes"
              let senP ← reqNat rJ "senPresent"
              let senY ← reqNat rJ "senYes"
              ensure (depP ≤ chamberSize .representantes) s!"depPresent ({depP}) exceeds 99"
              ensure (depY ≤ depP) s!"depYes ({depY}) cannot exceed depPresent ({depP})"
              ensure (senP ≤ chamberSize .senadores) s!"senPresent ({senP}) exceeds 31"
              ensure (senY ≤ senP) s!"senYes ({senY}) cannot exceed senPresent ({senP})"
              .ok (.overrideObjections depP depY senP senY)
          | "acceptObjections" => .ok AssemblyResponse.acceptObjections
          | "disapproveBill"   => .ok AssemblyResponse.disapproveBill
          | other              => .error s!"unknown response.kind: {other}"
        .ok (.objections dE dA resp)
    | other => .error s!"unknown action.kind: {other}"
  let outcome := resolveVeto billKind act
  let thms : List String := [
    "constitutional_law_not_subject_to_executive_review",
    "executive_silence_past_ten_days_enacts",
    "late_objections_past_ten_days_enact",
    "assembly_silence_past_thirty_days_accepts_veto",
    "assembly_disapproval_lapses_until_next_legislature",
    "override_requires_both_chambers_three_fifths",
    "deputies_thresholds",
    "senate_thresholds"
  ]
  pure <| Json.mkObj [
    ("ok", toJson true),
    ("op", toJson "veto"),
    ("outcome", toJson (vetoOutcomeName outcome)),
    ("articles", toJson (["88", "94", "137", "138", "139", "140", "144", "145", "331"] : List String)),
    ("theorems", toJson thms)
  ]

private def evalAmendment331 (j : Json) : Except String Json := do
  let pJ ← reqObj j "path"
  let plJ ← reqObj j "plebiscite"
  let yesV ← reqNat plJ "yesVotes"
  let otherV ← reqNat plJ "otherValidVotes"
  let blankV ← optNat plJ "blankVotes" 0
  let voidV ← optNat plJ "voidVotes" 0
  let regV ← reqNat plJ "registeredVoters"
  ensure (regV ≥ 1) "registeredVoters must be at least 1"
  let pleb : PlebisciteResult := {
    yesVotes         := yesV
    otherValidVotes  := otherV
    blankVotes       := blankV
    voidVotes        := voidV
    registeredVoters := regV
  }
  ensure (pleb.totalVotesCast ≤ pleb.registeredVoters)
    s!"totalVotesCast ({pleb.totalVotesCast}) cannot exceed registeredVoters ({pleb.registeredVoters})"
  let path ← match ← reqStr pJ "kind" with
    | "iniciativaPopular" =>
        let sigs ← reqNat pJ "signatures"
        let months ← reqNat pJ "monthsBeforeElection"
        let isSub ← optBool pJ "isSubstituteFormula" false
        ensure (sigs ≤ regV) s!"signatures ({sigs}) cannot exceed registeredVoters ({regV})"
        .ok (.iniciativaPopular sigs months isSub)
    | "iniciativaLegislativa" =>
        let sponsors ← reqNat pJ "asambleaSponsors"
        let months ← reqNat pJ "monthsBeforeElection"
        ensure (sponsors ≤ chamberSize .asambleaGeneral) s!"asambleaSponsors ({sponsors}) exceeds 130"
        .ok (.iniciativaLegislativa sponsors months)
    | "convencionConstituyente" =>
        let agYes ← reqNat pJ "asambleaYes"
        let convTot ← reqNat pJ "conventionTotal"
        let convYes ← reqNat pJ "conventionYes"
        ensure (agYes ≤ chamberSize .asambleaGeneral) s!"asambleaYes ({agYes}) exceeds 130"
        ensure (convTot ≥ 1) "conventionTotal must be at least 1"
        ensure (convYes ≤ convTot) s!"conventionYes ({convYes}) cannot exceed conventionTotal ({convTot})"
        .ok (.convencionConstituyente agYes convTot convYes)
    | "leyConstitucional" =>
        let depYes ← reqNat pJ "deputiesYes"
        let senYes ← reqNat pJ "senateYes"
        ensure (depYes ≤ chamberSize .representantes) s!"deputiesYes ({depYes}) exceeds 99"
        ensure (senYes ≤ chamberSize .senadores) s!"senateYes ({senYes}) exceeds 31"
        .ok (.leyConstitucional depYes senYes)
    | other => .error s!"unknown path.kind: {other}"
  let res := evaluateAmendment path pleb
  let (ratified, schedOpt) := match res with
    | .ratified s => (true, some (scheduleName s))
    | .rejected   => (false, none)
  let thms : List String := [
    "amendmentSucceeds_iff_ratified",
    "every_amendment_requires_plebiscite_majority",
    "popular_initiative_requires_ten_percent_and_35_floor",
    "legislative_initiative_requires_52_and_35_floor",
    "late_legislative_initiative_defers_not_fails",
    "art331_a_substitute_three_month_cutoff",
    "ley_constitucional_requires_two_thirds_each_chamber",
    "blank_and_void_ballots_defeat_plebiscite",
    "art331_d_vs_b_floor_separation"
  ]
  pure <| Json.mkObj [
    ("ok", toJson true),
    ("op", toJson "amendment331"),
    ("ratified", toJson ratified),
    ("schedule", match schedOpt with | some s => toJson s | none => Json.null),
    ("scheduledIfMet", toJson (scheduleName (plebisciteSchedule path))),
    ("validVotes", toJson pleb.validVotes),
    ("totalVotesCast", toJson pleb.totalVotesCast),
    ("passesAbsolute", toJson (plebiscitePassesAbsolute pleb)),
    ("passesWith35Floor", toJson (plebiscitePassesWith35Floor pleb)),
    ("articles", toJson (["331"] : List String)),
    ("theorems", toJson thms)
  ]

def dispatch (raw : String) : Json :=
  match Json.parse raw with
  | .error e =>
      Json.mkObj [("ok", toJson false), ("error", toJson s!"invalid json: {e}")]
  | .ok j =>
      let res := do
        let op ← reqStr j "op"
        match op with
        | "majorities"   => evalMajorities j
        | "eligibility"  => evalEligibility j
        | "veto"         => evalVeto j
        | "amendment331" => evalAmendment331 j
        | other          => .error s!"unknown op: {other}"
      match res with
      | .ok out  => out
      | .error e => Json.mkObj [("ok", toJson false), ("error", toJson e)]

end UyLaw.Rules.Cli

def main : IO UInt32 := do
  let input ← (← IO.getStdin).readToEnd
  let out := UyLaw.Rules.Cli.dispatch input
  IO.println out.compress
  match out.getObjValAs? Bool "ok" with
  | .ok true => pure 0
  | _        => pure 1
