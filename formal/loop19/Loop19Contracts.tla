------------------------ MODULE Loop19Contracts ------------------------
EXTENDS Naturals, FiniteSets

(***************************************************************************
 Bounded abstraction of one sample join and one policy selection. This is not
 a proof of the Python joiner, a real feed's publication history, numerical
 calibration, file hashes, or production behavior. PastKnown means publication
 is independently known at or before issuance; FutureKnown means after it;
 Unknown means no reliable publication time. Closed means the exact source
 interval is complete by issuance; Open means it is not. These are independent
 of row presence. An older row exists conceptually but must not fill a missing
 exact key. The permit archive has no publication time and is descriptive.

 TLC from this directory: java -cp /path/to/tla2tools.jar tlc2.TLC
   -config Normal.cfg Loop19Contracts.tla
 Substitute each named negative config to obtain its invariant counterexample.
 The configs select model mutations, not mutations of the production code.
 Writing this model does not itself run TLC.
***************************************************************************)
CONSTANTS FutureFeature, DescriptivePermit, EarlyEvaluation

Candidates == {"OFF", "P3"}
Availability == {"PastKnown", "FutureKnown", "Unknown"}
Keys == {"Closed", "Open"}
Snapshots == [availability : Availability, key : Keys,
              row : BOOLEAN, permitRow : BOOLEAN]
MissingSnapshot == [availability |-> "Unknown", key |-> "Open",
                    row |-> FALSE, permitRow |-> FALSE]
None == "None"
Values == {"Missing", "Exact", "Stale"}
Phases == {"Start", "Snapshot", "Joined", "Calibrated", "Locked", "Evaluated"}

VARIABLES phase, snapshot, externalValue, permitFeature, labelFeature,
          observedLabel, descriptivePermit, calibrationDone, finalist,
          active, firstLock, lockCount, holdoutRead
vars == <<phase, snapshot, externalValue, permitFeature, labelFeature,
          observedLabel, descriptivePermit, calibrationDone, finalist,
          active, firstLock, lockCount, holdoutRead>>

Init ==
  /\ phase = "Start"
  /\ snapshot = MissingSnapshot
  /\ externalValue = "Missing"
  /\ permitFeature = FALSE
  /\ labelFeature = FALSE
  /\ observedLabel = FALSE
  /\ descriptivePermit = FALSE
  /\ calibrationDone = FALSE
  /\ finalist = None
  /\ active = {}
  /\ firstLock = None
  /\ lockCount = 0
  /\ holdoutRead = FALSE

TakeSnapshot(s) ==
  /\ phase = "Start"
  /\ s \in Snapshots
  /\ phase' = "Snapshot"
  /\ snapshot' = s
  /\ UNCHANGED <<externalValue, permitFeature, labelFeature, observedLabel,
                  descriptivePermit, calibrationDone, finalist, active,
                  firstLock, lockCount, holdoutRead>>

\* The observed outcome and descriptive permit sidecar are distinct from the
\* predictor inputs. Exactly one external key is queried; never use a stale row.
Join ==
  /\ phase = "Snapshot"
  /\ phase' = "Joined"
  /\ externalValue' =
       (IF snapshot.row /\
           ((snapshot.availability = "PastKnown" /\ snapshot.key = "Closed")
            \/ (FutureFeature /\ (snapshot.availability = "FutureKnown" \/
                                     snapshot.key = "Open")))
        THEN "Exact" ELSE "Missing")
  /\ observedLabel' = TRUE
  /\ descriptivePermit' = snapshot.permitRow
  /\ permitFeature' = (DescriptivePermit /\ snapshot.permitRow)
  /\ labelFeature' = FALSE
  /\ UNCHANGED <<snapshot, calibrationDone, finalist, active, firstLock,
                  lockCount, holdoutRead>>

\* The abstract calibration result is nondeterministic; no score or optimality
\* is claimed. Its role is separate from the subsequent holdout read.
Calibrate(c) ==
  /\ phase = "Joined"
  /\ c \in Candidates
  /\ phase' = "Calibrated"
  /\ calibrationDone' = TRUE
  /\ finalist' = c
  /\ UNCHANGED <<snapshot, externalValue, permitFeature, labelFeature,
                  observedLabel, descriptivePermit, active, firstLock,
                  lockCount, holdoutRead>>

Pin ==
  /\ phase = "Calibrated"
  /\ calibrationDone /\ finalist \in Candidates /\ lockCount = 0
  /\ phase' = "Locked"
  /\ active' = {finalist}
  /\ firstLock' = finalist
  /\ lockCount' = 1
  /\ UNCHANGED <<snapshot, externalValue, permitFeature, labelFeature,
                  observedLabel, descriptivePermit, calibrationDone,
                  finalist, holdoutRead>>

ReadHoldout ==
  /\ (phase = "Locked" \/ (EarlyEvaluation /\ phase \in {"Joined", "Calibrated"}))
  /\ ~holdoutRead
  /\ phase' = "Evaluated"
  /\ holdoutRead' = TRUE
  /\ UNCHANGED <<snapshot, externalValue, permitFeature, labelFeature,
                  observedLabel, descriptivePermit, calibrationDone,
                  finalist, active, firstLock, lockCount>>

Terminal == /\ phase = "Evaluated" /\ UNCHANGED vars
Next == (\E s \in Snapshots : TakeSnapshot(s)) \/ Join \/
        (\E c \in Candidates : Calibrate(c)) \/ Pin \/ ReadHoldout \/ Terminal
Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ phase \in Phases
  /\ snapshot \in Snapshots \cup {MissingSnapshot}
  /\ externalValue \in Values
  /\ permitFeature \in BOOLEAN /\ labelFeature \in BOOLEAN
  /\ observedLabel \in BOOLEAN /\ descriptivePermit \in BOOLEAN
  /\ calibrationDone \in BOOLEAN
  /\ finalist \in Candidates \cup {None}
  /\ active \subseteq Candidates
  /\ firstLock \in Candidates \cup {None}
  /\ lockCount \in 0..1
  /\ holdoutRead \in BOOLEAN

\* Applies to the external predictor; permit and label have separate checks.
CausalLearningInput ==
  externalValue = "Exact" =>
    /\ snapshot \in Snapshots
    /\ snapshot.row
    /\ snapshot.availability = "PastKnown"
    /\ snapshot.key = "Closed"

ExactKeyMissingRetained ==
  /\ externalValue # "Stale"
  /\ (snapshot \in Snapshots /\ ~snapshot.row => externalValue = "Missing")
  /\ (phase \in {"Joined", "Calibrated", "Locked", "Evaluated"} /\
      snapshot \in Snapshots /\ snapshot.row /\
      snapshot.availability = "PastKnown" /\ snapshot.key = "Closed"
      => externalValue = "Exact")

PermitSeparated == ~permitFeature
LabelSeparated == ~labelFeature
EvaluationAfterLock == holdoutRead =>
  /\ calibrationDone /\ finalist \in Candidates
  /\ lockCount = 1 /\ active = {finalist} /\ firstLock = finalist

\* firstLock is write-once history, permitting a state invariant to detect any
\* subsequent change of the pinned identity or addition of an active policy.
SingleStableLock ==
  /\ (lockCount = 0 => active = {} /\ firstLock = None)
  /\ (lockCount = 1 => /\ calibrationDone /\ finalist \in Candidates
                         /\ firstLock = finalist /\ active = {firstLock})
=============================================================================
