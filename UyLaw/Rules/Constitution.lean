import UyLaw.Basic

/-!
# UyLaw.Rules.Constitution — Phase 4 Constitutional Rules Formalization

Hand-formalized executable rules and universal theorems for four bounded slices
of the *Constitución de la República Oriental del Uruguay* (1967, consolidated
IMPO text `constitucion/1967-1967`):

1. **Chambers & Constitutional Majorities** (Arts. 88, 94, 104, 138, 331)
2. **Citizenship & Public Office Eligibility** (Arts. 73–76, 80, 90, 98, 151, 152)
3. **Presidential Veto (*Observaciones*) & Override** (Arts. 137–145, 331.D)
4. **Constitutional Amendment Pathways** (Art. 331 A–D)

The SHA-256 digests of the IMPO source texts for all formalized articles
(Arts. 73–76, 80, 88, 90, 94, 98, 104, 137–145, 151–152, 331) are pinned in
`golden/constitucion-pilot.json` and enforced by `tools/check_golden.py` so any
constitutional amendment in IMPO data fails CI until these rules are reviewed.

Core Lean 4 only — zero Mathlib, zero `sorry`, zero `native_decide`, zero extra axioms.
-/

namespace UyLaw.Rules.Constitution

-- ============================================================================
-- 1. Chambers & Constitutional Majorities (Arts. 88, 94, 138, 331)
-- ============================================================================

/-- Legislative chambers of the Republic (Arts. 88, 94). -/
inductive Chamber where
  | representantes   -- Art. 88: 99 deputies
  | senadores        -- Art. 94: 30 elected senators + Vice President (voice & vote) = 31
  | asambleaGeneral  -- Joint session of both chambers = 130
  deriving DecidableEq, Repr

/-- Total voting component count of each chamber (Arts. 88, 94). -/
def chamberSize : Chamber → Nat
  | .representantes  => 99
  | .senadores       => 31
  | .asambleaGeneral => 130

/-- Art. 88: minimum deputies per Department across Uruguay's 19 Departments. -/
def minDeputiesPerDepartment : Nat := 2
def departmentsCount : Nat := 19

/-- Simple majority of votes cast (`yes > no`). -/
def simpleMajority (yes no : Nat) : Bool :=
  decide (yes > no)

/-- Absolute majority of a total body (`yes > total / 2`, exact integer `2 * yes > total`). -/
def absoluteMajority (yes total : Nat) : Bool :=
  decide (2 * yes > total)

/-- Two-fifths of a total body (Art. 331.B: `5 * yes ≥ 2 * total`). -/
def twoFifths (yes total : Nat) : Bool :=
  decide (5 * yes ≥ 2 * total)

/-- Three-fifths of a total or present body (Art. 138: `5 * yes ≥ 3 * total`). -/
def threeFifths (yes total : Nat) : Bool :=
  decide (5 * yes ≥ 3 * total)

/-- Two-thirds of a total body (Arts. 88, 331.D: `3 * yes ≥ 2 * total`). -/
def twoThirds (yes total : Nat) : Bool :=
  decide (3 * yes ≥ 2 * total)

theorem asamblea_size_eq_sum :
    chamberSize .asambleaGeneral = chamberSize .representantes + chamberSize .senadores := by
  decide +kernel

theorem department_floor_fits_deputies :
    departmentsCount * minDeputiesPerDepartment ≤ chamberSize .representantes := by
  decide +kernel

theorem twoThirds_implies_threeFifths (yes total : Nat) :
    twoThirds yes total = true → threeFifths yes total = true := by
  unfold twoThirds threeFifths
  simp only [decide_eq_true_eq]
  omega

theorem threeFifths_implies_absoluteMajority (yes total : Nat) (ht : total > 0) :
    threeFifths yes total = true → absoluteMajority yes total = true := by
  unfold threeFifths absoluteMajority
  simp only [decide_eq_true_eq]
  omega

theorem absoluteMajority_implies_twoFifths (yes total : Nat) :
    absoluteMajority yes total = true → twoFifths yes total = true := by
  unfold absoluteMajority twoFifths
  simp only [decide_eq_true_eq]
  omega

-- Exact concrete thresholds for Uruguay's three legislative bodies:

theorem deputies_thresholds :
    absoluteMajority 50 (chamberSize .representantes) = true ∧
    absoluteMajority 49 (chamberSize .representantes) = false ∧
    threeFifths 60 (chamberSize .representantes) = true ∧
    threeFifths 59 (chamberSize .representantes) = false ∧
    twoThirds 66 (chamberSize .representantes) = true ∧
    twoThirds 65 (chamberSize .representantes) = false := by
  decide +kernel

theorem senate_thresholds :
    absoluteMajority 16 (chamberSize .senadores) = true ∧
    absoluteMajority 15 (chamberSize .senadores) = false ∧
    threeFifths 19 (chamberSize .senadores) = true ∧
    threeFifths 18 (chamberSize .senadores) = false ∧
    twoThirds 21 (chamberSize .senadores) = true ∧
    twoThirds 20 (chamberSize .senadores) = false := by
  decide +kernel

theorem asamblea_thresholds :
    twoFifths 52 (chamberSize .asambleaGeneral) = true ∧
    twoFifths 51 (chamberSize .asambleaGeneral) = false ∧
    absoluteMajority 66 (chamberSize .asambleaGeneral) = true ∧
    absoluteMajority 65 (chamberSize .asambleaGeneral) = false ∧
    threeFifths 78 (chamberSize .asambleaGeneral) = true ∧
    threeFifths 77 (chamberSize .asambleaGeneral) = false ∧
    twoThirds 87 (chamberSize .asambleaGeneral) = true ∧
    twoThirds 86 (chamberSize .asambleaGeneral) = false := by
  decide +kernel

-- ============================================================================
-- 2. Citizenship & Public Office Eligibility (Arts. 73–76, 80, 90, 98, 151–152)
-- ============================================================================

/-- Citizenship status under Arts. 73–75. -/
inductive Citizenship where
  | natural
  | legal (yearsSinceCarta : Nat) (bySpecialGrace : Bool)
  | nonCitizen
  deriving DecidableEq, Repr

/-- Prior executive tenure relevant to Art. 152 non-consecutive reelection bars.
    Covers the elected President, the Vice President, and any other citizen who
    exercised the Presidency (e.g. a Senator under Arts. 153–156):
    - Inciso 1–2: President barred 5 years from President & Vice President; Vice
      President barred 5 years from Vice President, not from President unless
      incisos 3–4 apply.
    - Inciso 3: Vice President or any citizen who served as President by
      definitive vacancy for > 1 year is barred 5 years from both offices.
    - Inciso 4: Vice President or any citizen exercising the Presidency during
      the 3 months prior to the election cannot be elected President. -/
inductive PriorExecutiveRole where
  | none
  | formerPresident (yearsSinceExit : Nat)
  | formerVicePresident
      (yearsSinceExit : Nat)
      (actedDefinitiveOverOneYear : Bool)
      (actedInLastThreeMonths : Bool)
  | citizenActingPresident
      (yearsSinceExit : Nat)
      (actedDefinitiveOverOneYear : Bool)
      (actedInLastThreeMonths : Bool)
  deriving DecidableEq, Repr

/-- A candidate/citizen record for eligibility checks. -/
structure Person where
  age         : Nat
  citizenship : Citizenship
  suspended   : Bool := false -- Art. 80 suspension grounds
  priorRole   : PriorExecutiveRole := .none
  deriving DecidableEq, Repr

/-- Art. 75: whether a citizen can currently exercise citizenship rights.
    Legal citizens under A) and B) must wait 3 years after grant of the carta;
    special grace under C) is exempt from the 3-year delay. -/
def canExerciseCitizenship (p : Person) : Bool :=
  if p.suspended then false
  else match p.citizenship with
    | .natural            => true
    | .legal yrs grace    => grace || decide (yrs ≥ 3)
    | .nonCitizen         => false

/-- Effective years of exercise of legal citizenship (after Art. 75's 3-year waiting period
    for regular grants, or from grant for special grace). -/
def legalExerciseYears (yrs : Nat) (grace : Bool) : Nat :=
  if grace then yrs else yrs - 3

/-- Art. 76: public employment eligibility (higher-education professors are exempt). -/
def canHoldPublicEmployment (p : Person) (isHigherEdProfessor : Bool) : Bool :=
  if isHigherEdProfessor then true
  else canExerciseCitizenship p

/-- Art. 90: Representante requires natural citizenship in exercise, or legal
    citizenship with 5 years of exercise, and age ≥ 25. -/
def eligibleForRepresentante (p : Person) : Bool :=
  if p.suspended || !decide (p.age ≥ 25) then false
  else match p.citizenship with
    | .natural         => true
    | .legal yrs grace => decide (legalExerciseYears yrs grace ≥ 5)
    | .nonCitizen      => false

/-- Art. 98: Senador requires natural citizenship in exercise, or legal
    citizenship with 7 years of exercise, and age ≥ 30. -/
def eligibleForSenador (p : Person) : Bool :=
  if p.suspended || !decide (p.age ≥ 30) then false
  else match p.citizenship with
    | .natural         => true
    | .legal yrs grace => decide (legalExerciseYears yrs grace ≥ 7)
    | .nonCitizen      => false

/-- Art. 152: non-consecutive reelection check for the Presidency. -/
def passesReelectionRuleForPresident (role : PriorExecutiveRole) : Bool :=
  match role with
  | .none => true
  | .formerPresident yrs => decide (yrs ≥ 5)
  | .formerVicePresident yrs overYr last3m =>
      if last3m then false
      else if overYr then decide (yrs ≥ 5)
      else true
  | .citizenActingPresident yrs overYr last3m =>
      if last3m then false
      else if overYr then decide (yrs ≥ 5)
      else true

/-- Art. 152: non-consecutive reelection check for the Vice Presidency.
    Incisos 1–3 bar a former President, former Vice President, or any citizen who
    served as President by definitive vacancy for > 1 year until 5 years after exit.
    (Inciso 4's 3-month bar applies only to election as Presidente.) -/
def passesReelectionRuleForVicePresident (role : PriorExecutiveRole) : Bool :=
  match role with
  | .none => true
  | .formerPresident yrs => decide (yrs ≥ 5)
  | .formerVicePresident yrs _ _ => decide (yrs ≥ 5)
  | .citizenActingPresident yrs overYr _ =>
      if overYr then decide (yrs ≥ 5) else true

/-- Arts. 151 & 152: Presidente requires natural citizenship in exercise,
    age ≥ 35, and compliance with Art. 152 presidential reelection limits. -/
def eligibleForPresidente (p : Person) : Bool :=
  if p.suspended || !decide (p.age ≥ 35) then false
  else match p.citizenship with
    | .natural => passesReelectionRuleForPresident p.priorRole
    | _        => false

/-- Arts. 151 & 152: Vicepresidente requires natural citizenship in exercise,
    age ≥ 35, and compliance with Art. 152 vice-presidential reelection limits. -/
def eligibleForVicepresidente (p : Person) : Bool :=
  if p.suspended || !decide (p.age ≥ 35) then false
  else match p.citizenship with
    | .natural => passesReelectionRuleForVicePresident p.priorRole
    | _        => false

theorem president_implies_senador (p : Person) :
    eligibleForPresidente p = true → eligibleForSenador p = true := by
  cases p with
  | mk age cit susp role =>
    unfold eligibleForPresidente eligibleForSenador
    cases susp <;> cases cit <;> simp <;> omega

theorem senador_implies_representante (p : Person) :
    eligibleForSenador p = true → eligibleForRepresentante p = true := by
  cases p with
  | mk age cit susp role =>
    unfold eligibleForSenador eligibleForRepresentante
    cases susp <;> cases cit <;> simp <;> omega

theorem legal_citizen_never_president (age yrs : Nat) (grace susp : Bool) (role : PriorExecutiveRole) :
    eligibleForPresidente ⟨age, .legal yrs grace, susp, role⟩ = false := by
  unfold eligibleForPresidente
  split <;> rfl

theorem suspended_ineligible_all (p : Person) (hs : p.suspended = true) :
    eligibleForRepresentante p = false ∧
    eligibleForSenador p = false ∧
    eligibleForPresidente p = false ∧
    eligibleForVicepresidente p = false := by
  unfold eligibleForRepresentante eligibleForSenador eligibleForPresidente eligibleForVicepresidente
  simp [hs]

theorem higher_ed_exempt_from_citizenship (p : Person) :
    canHoldPublicEmployment p true = true := by
  rfl

theorem immediate_president_reelection_barred (age yrs : Nat) (h : yrs < 5) :
    eligibleForPresidente ⟨age, .natural, false, .formerPresident yrs⟩ = false ∧
    eligibleForVicepresidente ⟨age, .natural, false, .formerPresident yrs⟩ = false := by
  constructor
  · unfold eligibleForPresidente passesReelectionRuleForPresident
    split
    · rfl
    · simp only [decide_eq_false_iff_not]; omega
  · unfold eligibleForVicepresidente passesReelectionRuleForVicePresident
    split
    · rfl
    · simp only [decide_eq_false_iff_not]; omega

theorem vp_without_bars_eligible_for_president (age : Nat) (hage : age ≥ 35) :
    eligibleForPresidente ⟨age, .natural, false, .formerVicePresident 0 false false⟩ = true ∧
    eligibleForVicepresidente ⟨age, .natural, false, .formerVicePresident 0 false false⟩ = false := by
  unfold eligibleForPresidente eligibleForVicepresidente
    passesReelectionRuleForPresident passesReelectionRuleForVicePresident
  simp [hage]

/-- Art. 152 inc. 4: ANY citizen exercising the Presidency in the 3 months before
    the election is ineligible to be elected President. -/
theorem acting_citizen_three_month_bar (age yrs : Nat) (overYr : Bool) :
    eligibleForPresidente ⟨age, .natural, false, .citizenActingPresident yrs overYr true⟩ = false := by
  unfold eligibleForPresidente passesReelectionRuleForPresident
  split <;> rfl

/-- Art. 152 inc. 3: ANY citizen who served as President by definitive vacancy
    for > 1 year is barred from both President and Vice President until 5 years since exit. -/
theorem acting_citizen_definitive_vacancy_bar (age yrs : Nat) (last3m : Bool) (h : yrs < 5) :
    eligibleForPresidente ⟨age, .natural, false, .citizenActingPresident yrs true last3m⟩ = false ∧
    eligibleForVicepresidente ⟨age, .natural, false, .citizenActingPresident yrs true last3m⟩ = false := by
  constructor
  · unfold eligibleForPresidente passesReelectionRuleForPresident
    split
    · rfl
    · cases last3m
      · simp only [Bool.false_eq_true, ↓reduceIte, decide_eq_false_iff_not]; omega
      · rfl
  · unfold eligibleForVicepresidente passesReelectionRuleForVicePresident
    split
    · rfl
    · simp only [↓reduceIte, decide_eq_false_iff_not]; omega

/-- Boundary witness: legal citizen (non-grace) age 40 with 9 years since carta
    (6 years exercise): eligible as Representante, ineligible as Senador or Presidente. -/
theorem legal_citizen_boundary_witness :
    let p : Person := ⟨40, .legal 9 false, false, .none⟩
    eligibleForRepresentante p = true ∧
    eligibleForSenador p = false ∧
    eligibleForPresidente p = false := by
  decide +kernel

-- ============================================================================
-- 3. Presidential Veto (Observaciones) & Override (Arts. 137–145, 331.D)
-- ============================================================================

inductive BillKind where
  | ordinaryLaw
  | constitutionalLaw  -- Art. 331.D: not sent to Executive; promulgated by President of Asamblea General after plebiscite
  deriving DecidableEq, Repr

/-- Decision taken by the joint Chambers (Asamblea General) on an ordinary bill
    returned by the Executive with timely objections (Arts. 138–140, 145). -/
inductive AssemblyResponse where
  /-- Art. 138 / 145: attempt to reject executive objections (requires 3/5 of present in EACH chamber). -/
  | overrideObjections (depPresent depYes senPresent senYes : Nat)
  /-- Art. 138 / 139: accept or adjust to the executive objections. -/
  | acceptObjections
  /-- Art. 140: joint Chambers disapprove the returned bill outright, so it lapses until next Legislature. -/
  | disapproveBill
  deriving DecidableEq, Repr

inductive VetoAction where
  | promulgate
  | noAction (daysElapsed : Nat)
  | objections
      (daysElapsed          : Nat) -- Art. 137: must be ≤ 10 days
      (daysSinceConvocation : Nat) -- Art. 139: Assembly must act within ≤ 30 days
      (response             : AssemblyResponse)
  deriving DecidableEq, Repr

inductive VetoOutcome where
  | enacted
  | enactedBySilence                -- Art. 144: > 10 days without return (ordinary laws only)
  | vetoOverridden                  -- Arts. 138, 145: 3/5 of present in EACH chamber within 30 days
  | objectionsAccepted              -- Arts. 138, 139: timeout (> 30 days), acceptance, or < 3/5 in either chamber
  | lapsedUntilNextLegislature      -- Art. 140: joint Chambers disapprove returned bill outright
  | notSubjectToExecutiveReview     -- Art. 331.D: constitutional laws bypass Executive review/veto entirely
  | pendingExecutiveReview          -- ≤ 10 days, not yet promulgated or objected
  deriving DecidableEq, Repr

/-- Exact legislative veto resolution under Arts. 137–145 & 331.D.
    Constitutional laws (Art. 331.D) are never submitted to Executive review or
    veto; they enter into force upon plebiscite and are promulgated by the
    President of the Asamblea General. -/
def resolveVeto (kind : BillKind) (act : VetoAction) : VetoOutcome :=
  match kind with
  | .constitutionalLaw => .notSubjectToExecutiveReview
  | .ordinaryLaw =>
      match act with
      | .promulgate => .enacted
      | .noAction days =>
          if days > 10 then .enactedBySilence else .pendingExecutiveReview
      | .objections daysExec daysAssy resp =>
          if daysExec > 10 then .enactedBySilence
          else if daysAssy > 30 then .objectionsAccepted
          else match resp with
            | .overrideObjections depP depY senP senY =>
                if threeFifths depY depP && threeFifths senY senP then .vetoOverridden
                else .objectionsAccepted
            | .acceptObjections => .objectionsAccepted
            | .disapproveBill   => .lapsedUntilNextLegislature

/-- Art. 331.D: constitutional laws never undergo Executive review, veto, or
    10-day silent enactment (`resolveVeto .constitutionalLaw (.noAction 11)` is
    `.notSubjectToExecutiveReview`, not `.enactedBySilence`). -/
theorem constitutional_law_not_subject_to_executive_review (act : VetoAction) :
    resolveVeto .constitutionalLaw act = .notSubjectToExecutiveReview := by
  rfl

theorem executive_silence_past_ten_days_enacts (days : Nat) (h : days > 10) :
    resolveVeto .ordinaryLaw (.noAction days) = .enactedBySilence := by
  unfold resolveVeto
  simp [h]

theorem late_objections_past_ten_days_enact (dE dA : Nat) (resp : AssemblyResponse) (h : dE > 10) :
    resolveVeto .ordinaryLaw (.objections dE dA resp) = .enactedBySilence := by
  unfold resolveVeto
  simp [h]

theorem assembly_silence_past_thirty_days_accepts_veto
    (dE dA : Nat) (resp : AssemblyResponse) (hE : dE ≤ 10) (hA : dA > 30) :
    resolveVeto .ordinaryLaw (.objections dE dA resp) = .objectionsAccepted := by
  unfold resolveVeto
  have hnotE : ¬ (dE > 10) := by omega
  simp [hnotE, hA]

/-- Art. 140: if the joint Chambers disapprove the returned bill outright within
    the 30-day window, it lapses and cannot be re-introduced until the next Legislature. -/
theorem assembly_disapproval_lapses_until_next_legislature
    (dE dA : Nat) (hE : dE ≤ 10) (hA : dA ≤ 30) :
    resolveVeto .ordinaryLaw (.objections dE dA .disapproveBill) = .lapsedUntilNextLegislature := by
  unfold resolveVeto
  have hnotE : ¬ (dE > 10) := by omega
  have hnotA : ¬ (dA > 30) := by omega
  simp [hnotE, hnotA]

theorem override_requires_both_chambers_three_fifths
    (dE dA dP dY sP sY : Nat)
    (h : resolveVeto .ordinaryLaw (.objections dE dA (.overrideObjections dP dY sP sY)) = .vetoOverridden) :
    dE ≤ 10 ∧ dA ≤ 30 ∧ 5 * dY ≥ 3 * dP ∧ 5 * sY ≥ 3 * sP := by
  unfold resolveVeto at h
  by_cases hE : dE > 10
  · simp [hE] at h
  · by_cases hA : dA > 30
    · simp [hE, hA] at h
    · simp only [hE, hA, ↓reduceIte] at h
      split at h
      · rename_i hboth
        simp only [Bool.and_eq_true, threeFifths, decide_eq_true_eq] at hboth
        omega
      · contradiction

theorem override_monotone_in_yes_votes
    (dE dA dP dY1 dY2 sP sY1 sY2 : Nat)
    (h1 : dY1 ≤ dY2) (h2 : sY1 ≤ sY2)
    (hov : resolveVeto .ordinaryLaw (.objections dE dA (.overrideObjections dP dY1 sP sY1)) = .vetoOverridden) :
    resolveVeto .ordinaryLaw (.objections dE dA (.overrideObjections dP dY2 sP sY2)) = .vetoOverridden := by
  have ⟨hE, hA, hd, hs⟩ := override_requires_both_chambers_three_fifths dE dA dP dY1 sP sY1 hov
  unfold resolveVeto
  have hnotE : ¬ (dE > 10) := by omega
  have hnotA : ¬ (dA > 30) := by omega
  have hd2 : threeFifths dY2 dP = true := by
    unfold threeFifths; simp only [decide_eq_true_eq]; omega
  have hs2 : threeFifths sY2 sP = true := by
    unfold threeFifths; simp only [decide_eq_true_eq]; omega
  simp [hnotE, hnotA, hd2, hs2]

-- ============================================================================
-- 4. Constitutional Amendment Pathways (Art. 331 A–D)
-- ============================================================================

/-- Plebiscite vote breakdown under Art. 331.
    - Art. 331 A & B require an absolute majority *"de los ciudadanos que concurran
      a los comicios"* (every voter turning out, including those who cast blank,
      void, or non-"Sí" ballots) AND ≥ 35% of registered voters.
    - Art. 331 D requires an absolute majority *"de los votos emitidos"* (all
      ballots cast, including blank and void ballots), with no 35% floor.
    - Art. 331 C requires a majority *"de sufragios"* AND ≥ 35% of registered voters. -/
structure PlebisciteResult where
  yesVotes         : Nat
  otherValidVotes  : Nat  -- "No" ballots (or election voters not including a "Sí" ballot)
  blankVotes       : Nat
  voidVotes        : Nat
  registeredVoters : Nat
  deriving DecidableEq, Repr

/-- Valid non-blank, non-void ballots (`yesVotes + otherValidVotes`). -/
def PlebisciteResult.validVotes (p : PlebisciteResult) : Nat :=
  p.yesVotes + p.otherValidVotes

/-- Total ballots cast / turnout (`yesVotes + otherValidVotes + blankVotes + voidVotes`),
    matching Art. 331 A/B (*"ciudadanos que concurran a los comicios"*) and
    Art. 331 D (*"votos emitidos"*). -/
def PlebisciteResult.totalVotesCast (p : PlebisciteResult) : Nat :=
  p.yesVotes + p.otherValidVotes + p.blankVotes + p.voidVotes

/-- Art. 331 A, B, C ratification: absolute majority of total ballots cast
    (including blank and void ballots) AND ≥ 35% of registered voters. -/
def plebiscitePassesWith35Floor (p : PlebisciteResult) : Bool :=
  absoluteMajority p.yesVotes p.totalVotesCast &&
  decide (100 * p.yesVotes ≥ 35 * p.registeredVoters)

/-- Art. 331 D ratification (*leyes constitucionales*): absolute majority of all
    *votos emitidos* (including blank and void ballots), with no 35% floor. -/
def plebiscitePassesAbsolute (p : PlebisciteResult) : Bool :=
  absoluteMajority p.yesVotes p.totalVotesCast

/-- When an Art. 331 amendment project is submitted to plebiscite.
    Under Art. 331 (penultimate paragraph of C): A/B projects filed ≥ 6 months
    before the next election (or ≥ 3 months for an Asamblea General substitute
    formula under A) go to the next election; those filed later do NOT fail,
    they are submitted at the *elecciones subsiguientes*. -/
inductive PlebisciteSchedule where
  | nextElection
  | subsequentElection
  | specialConvocation  -- Art. 331 C (date set by Convention) & D (date set by constitutional law)
  deriving DecidableEq, Repr

inductive AmendmentPath where
  /-- Art. 331.A: ≥ 10% of registered voters (`isSubstituteFormula = false`: 6-month cutoff;
      `isSubstituteFormula = true`: Asamblea General substitute formula, 3-month cutoff). -/
  | iniciativaPopular (signatures : Nat) (monthsBeforeElection : Nat) (isSubstituteFormula : Bool := false)
  /-- Art. 331.B: ≥ 2/5 of Asamblea General (52/130); 6-month cutoff for next vs subsequent election. -/
  | iniciativaLegislativa (asambleaSponsors : Nat) (monthsBeforeElection : Nat)
  /-- Art. 331.C: absolute majority of Asamblea General (66/130) + absolute majority of Convention. -/
  | convencionConstituyente (asambleaYes : Nat) (conventionTotal conventionYes : Nat)
  /-- Art. 331.D: 2/3 of total components of EACH chamber (66/99 and 21/31) in same legislature. -/
  | leyConstitucional (deputiesYes : Nat) (senateYes : Nat)
  deriving DecidableEq, Repr

/-- Which election / plebiscite date an Art. 331 project is scheduled for. -/
def plebisciteSchedule : AmendmentPath → PlebisciteSchedule
  | .iniciativaPopular _ months isSub =>
      let cutoff := if isSub then 3 else 6
      if months ≥ cutoff then .nextElection else .subsequentElection
  | .iniciativaLegislativa _ months =>
      if months ≥ 6 then .nextElection else .subsequentElection
  | .convencionConstituyente _ _ _ => .specialConvocation
  | .leyConstitucional _ _ => .specialConvocation

inductive AmendmentOutcome where
  | ratified (schedule : PlebisciteSchedule)
  | rejected
  deriving DecidableEq, Repr

/-- Substantive initiation and plebiscite ratification requirements under Art. 331. -/
def amendmentRequirementsMet (path : AmendmentPath) (pleb : PlebisciteResult) : Bool :=
  match path with
  | .iniciativaPopular sigs _ _ =>
      decide (10 * sigs ≥ pleb.registeredVoters) &&
      plebiscitePassesWith35Floor pleb
  | .iniciativaLegislativa sponsors _ =>
      twoFifths sponsors (chamberSize .asambleaGeneral) &&
      plebiscitePassesWith35Floor pleb
  | .convencionConstituyente agYes convTotal convYes =>
      absoluteMajority agYes (chamberSize .asambleaGeneral) &&
      absoluteMajority convYes convTotal &&
      plebiscitePassesWith35Floor pleb
  | .leyConstitucional depYes senYes =>
      twoThirds depYes (chamberSize .representantes) &&
      twoThirds senYes (chamberSize .senadores) &&
      plebiscitePassesAbsolute pleb

/-- Full Art. 331 evaluation returning both ratification outcome and plebiscite schedule.
    Projects under A/B filed inside the 6-month (or 3-month substitute) window are
    scheduled for `.subsequentElection` and still ratify if their initiation and
    plebiscite thresholds are met. -/
def evaluateAmendment (path : AmendmentPath) (pleb : PlebisciteResult) : AmendmentOutcome :=
  if amendmentRequirementsMet path pleb then .ratified (plebisciteSchedule path) else .rejected

/-- Boolean projection: whether the amendment path + plebiscite ratifies into force
    (at either the next, subsequent, or specially convoked plebiscite). -/
def amendmentSucceeds (path : AmendmentPath) (pleb : PlebisciteResult) : Bool :=
  amendmentRequirementsMet path pleb

theorem amendmentSucceeds_iff_ratified (path : AmendmentPath) (pleb : PlebisciteResult) :
    amendmentSucceeds path pleb = true ↔
    evaluateAmendment path pleb = .ratified (plebisciteSchedule path) := by
  unfold amendmentSucceeds evaluateAmendment
  cases amendmentRequirementsMet path pleb <;> simp

theorem every_amendment_requires_plebiscite_majority (path : AmendmentPath) (pleb : PlebisciteResult) :
    amendmentSucceeds path pleb = true → 2 * pleb.yesVotes > pleb.totalVotesCast := by
  cases path <;>
    unfold amendmentSucceeds amendmentRequirementsMet plebiscitePassesWith35Floor
      plebiscitePassesAbsolute absoluteMajority <;>
    simp only [Bool.and_eq_true, decide_eq_true_eq] <;>
    omega

theorem popular_initiative_requires_ten_percent_and_35_floor
    (sigs months : Nat) (isSub : Bool) (pleb : PlebisciteResult)
    (h : amendmentSucceeds (.iniciativaPopular sigs months isSub) pleb = true) :
    10 * sigs ≥ pleb.registeredVoters ∧
    100 * pleb.yesVotes ≥ 35 * pleb.registeredVoters := by
  unfold amendmentSucceeds amendmentRequirementsMet plebiscitePassesWith35Floor at h
  simp only [Bool.and_eq_true, decide_eq_true_eq] at h
  omega

theorem legislative_initiative_requires_52_and_35_floor
    (sponsors months : Nat) (pleb : PlebisciteResult)
    (h : amendmentSucceeds (.iniciativaLegislativa sponsors months) pleb = true) :
    sponsors ≥ 52 ∧ 100 * pleb.yesVotes ≥ 35 * pleb.registeredVoters := by
  unfold amendmentSucceeds amendmentRequirementsMet twoFifths chamberSize plebiscitePassesWith35Floor at h
  simp only [Bool.and_eq_true, decide_eq_true_eq] at h
  omega

/-- Art. 331 A/B six-month rule: filing < 6 months before the next election does
    NOT reject the amendment; it defers the plebiscite to `.subsequentElection`. -/
theorem late_legislative_initiative_defers_not_fails
    (sponsors months : Nat) (pleb : PlebisciteResult)
    (hs : sponsors ≥ 52) (hm : months < 6)
    (hp : plebiscitePassesWith35Floor pleb = true) :
    evaluateAmendment (.iniciativaLegislativa sponsors months) pleb = .ratified .subsequentElection := by
  unfold evaluateAmendment amendmentRequirementsMet plebisciteSchedule twoFifths chamberSize
  have h52 : decide (5 * sponsors ≥ 2 * 130) = true := by
    simp only [decide_eq_true_eq]; omega
  have hlt : ¬ (months ≥ 6) := by omega
  simp [h52, hp, hlt]

/-- Art. 331 A substitute-formula cutoff: an Asamblea General substitute formula
    filed between 3 and 5 months before the election still makes `.nextElection`,
    while a primary popular initiative filed at the same time defers to `.subsequentElection`. -/
theorem art331_a_substitute_three_month_cutoff :
    plebisciteSchedule (.iniciativaPopular 300000 4 true) = .nextElection ∧
    plebisciteSchedule (.iniciativaPopular 300000 4 false) = .subsequentElection ∧
    plebisciteSchedule (.iniciativaPopular 300000 2 true) = .subsequentElection := by
  decide +kernel

theorem ley_constitucional_requires_two_thirds_each_chamber
    (depY senY : Nat) (pleb : PlebisciteResult)
    (h : amendmentSucceeds (.leyConstitucional depY senY) pleb = true) :
    depY ≥ 66 ∧ senY ≥ 21 := by
  unfold amendmentSucceeds amendmentRequirementsMet twoThirds chamberSize at h
  simp only [Bool.and_eq_true, decide_eq_true_eq] at h
  omega

/-- Blank & void ballot witness (Art. 331 A/B *"ciudadanos que concurran a los comicios"*
    and Art. 331 D *"votos emitidos"*):
    800,000 Sí vs 600,000 No (57% of valid votes, and 40% ≥ 35% of 2,000,000 registered),
    PLUS 200,000 blank and 50,000 void ballots → total cast = 1,650,000, so
    2 × 800,000 = 1,600,000 ≤ 1,650,000. Both A/B and D MUST fail even though
    Sí beats valid votes! -/
theorem blank_and_void_ballots_defeat_plebiscite :
    let pleb : PlebisciteResult := ⟨800000, 600000, 200000, 50000, 2000000⟩
    absoluteMajority pleb.yesVotes pleb.validVotes = true ∧
    absoluteMajority pleb.yesVotes pleb.totalVotesCast = false ∧
    amendmentSucceeds (.iniciativaLegislativa 52 6) pleb = false ∧
    amendmentSucceeds (.leyConstitucional 66 21) pleb = false := by
  decide +kernel

/-- Concrete separation between Art. 331.D and Art. 331.B: a plebiscite winning
    600,000 Sí / 350,000 No / 30,000 blank / 20,000 void (= 1,000,000 cast, 60%)
    out of 2,000,000 registered voters (30% < 35%) ratifies a *Ley Constitucional* (D)
    at a special convocation, but fails a *Proyecto Legislativo* (B). -/
theorem art331_d_vs_b_floor_separation :
    let pleb : PlebisciteResult := ⟨600000, 350000, 30000, 20000, 2000000⟩
    evaluateAmendment (.leyConstitucional 66 21) pleb = .ratified .specialConvocation ∧
    evaluateAmendment (.iniciativaLegislativa 52 6) pleb = .rejected := by
  decide +kernel

end UyLaw.Rules.Constitution
