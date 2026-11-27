--------------------- MODULE ForecastCalibration ---------------------
EXTENDS Naturals, FiniteSets

(***************************************************************************
 Loop16 plan sections 3-5: bounded protocol, not a numerical MAE, hash,
 data-completeness, or operational-effect proof. C1 represents one of the
 eight calibrated candidates; C0 is the unchanged E1 baseline. The abstract
 validation outcome incorporates the specified strict improvement and tie
 rules; the model does not compute or verify them. Similarly, the heldout
 outcome is nondeterministic, not a measured result. Hashes are symbolic
 identity tokens, not a model of cryptography or file contents.

 Run from this directory with TLC on the classpath, for example:
   java -cp /path/to/tla2tools.jar tlc2.TLC -config Normal.cfg ForecastCalibration.tla
 Replace Normal.cfg with each named mutant config. Normal must satisfy the
 invariants; every mutant must produce an invariant-violation trace. TLC has
 not been run merely by writing this specification.
***************************************************************************)
CONSTANTS Leak, Relock, WrongFit, WeakUnityGuard

Candidates == {"C0", "C1"}
Labels == {"Train", "Validation"}
Outcomes == {"Better", "Equal", "Worse"}
NoValue == "None"
Hash(c) == IF c = "C0" THEN "hash-C0" ELSE "hash-C1"
Other(c) == IF c = "C0" THEN "C1" ELSE "C0"

VARIABLES phase, fitLabels, selectionLabels, selected, lockedCandidate,
          lockHash, firstCandidate, firstHash, lockCount, testRead,
          testResult, unityEntered
vars == <<phase, fitLabels, selectionLabels, selected, lockedCandidate,
          lockHash, firstCandidate, firstHash, lockCount, testRead,
          testResult, unityEntered>>

Init ==
  /\ phase = "Start"
  /\ fitLabels = NoValue
  /\ selectionLabels = NoValue
  /\ selected = NoValue
  /\ lockedCandidate = NoValue
  /\ lockHash = NoValue
  /\ firstCandidate = NoValue
  /\ firstHash = NoValue
  /\ lockCount = 0
  /\ testRead = FALSE
  /\ testResult = NoValue
  /\ unityEntered = FALSE

\* Fit provenance is explicit; WrongFit weakens only the training-label guard.
Fit(label) ==
  /\ phase = "Start"
  /\ label \in Labels
  /\ label = "Train" \/ (WrongFit /\ label = "Validation")
  /\ phase' = "Fitted"
  /\ fitLabels' = label
  /\ UNCHANGED <<selectionLabels, selected, lockedCandidate, lockHash,
                  firstCandidate, firstHash, lockCount, testRead,
                  testResult, unityEntered>>

\* v is the abstract validation comparison after the plan's tie-breaking.
\* Only validation labels are consulted for this decision.
Select(v) ==
  /\ phase = "Fitted"
  /\ v \in {"Better", "NotBetter"}
  /\ phase' = "Chosen"
  /\ selectionLabels' = "Validation"
  /\ selected' = IF v = "Better" THEN "C1" ELSE "C0"
  /\ UNCHANGED <<fitLabels, lockedCandidate, lockHash, firstCandidate,
                  firstHash, lockCount, testRead, testResult, unityEntered>>

\* A second lock, if the Relock guard is weakened, chooses the other identity.
\* firstCandidate/firstHash are write-once history, not a self-comparison.
Lock ==
  /\ phase = "Chosen" \/ (Relock /\ phase = "Tested")
  /\ lockCount < 2
  /\ LET c == IF phase = "Tested" THEN Other(lockedCandidate) ELSE selected
     IN /\ lockedCandidate' = c
        /\ lockHash' = Hash(c)
        /\ firstCandidate' = IF lockCount = 0 THEN c ELSE firstCandidate
        /\ firstHash' = IF lockCount = 0 THEN Hash(c) ELSE firstHash
  /\ lockCount' = lockCount + 1
  /\ phase' = "Locked"
  /\ UNCHANGED <<fitLabels, selectionLabels, selected, testRead, testResult,
                  unityEntered>>

\* One heldout observation. Leak weakens just the lock-before-read guard.
\* C0 compared with itself cannot strictly improve (or worsen).
ReadTest(outcome) ==
  /\ phase = "Locked" \/ (Leak /\ phase = "Chosen")
  /\ ~testRead
  /\ outcome \in Outcomes
  /\ lockedCandidate # "C0" \/ outcome = "Equal"
  /\ testRead' = TRUE
  /\ testResult' = outcome
  /\ phase' = "Tested"
  /\ UNCHANGED <<fitLabels, selectionLabels, selected, lockedCandidate,
                  lockHash, firstCandidate, firstHash, lockCount, unityEntered>>

\* WeakUnityGuard weakens only the strict heldout-improvement guard.
EnterUnity ==
  /\ phase = "Tested"
  /\ lockedCandidate = "C1"
  /\ testResult = "Better" \/ WeakUnityGuard
  /\ phase' = "Unity"
  /\ unityEntered' = TRUE
  /\ UNCHANGED <<fitLabels, selectionLabels, selected, lockedCandidate,
                  lockHash, firstCandidate, firstHash, lockCount, testRead,
                  testResult>>

Finish ==
  /\ phase = "Unity" \/
     (phase = "Tested" /\ (lockedCandidate = "C0" \/ testResult # "Better"))
  /\ phase' = "Done"
  /\ UNCHANGED <<fitLabels, selectionLabels, selected, lockedCandidate,
                  lockHash, firstCandidate, firstHash, lockCount, testRead,
                  testResult, unityEntered>>

Terminal == /\ phase = "Done" /\ UNCHANGED vars
Next == (\E label \in Labels: Fit(label)) \/
        (\E v \in {"Better", "NotBetter"}: Select(v)) \/ Lock \/
        (\E outcome \in Outcomes: ReadTest(outcome)) \/ EnterUnity \/
        Finish \/ Terminal
Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ phase \in {"Start", "Fitted", "Chosen", "Locked", "Tested", "Unity", "Done"}
  /\ fitLabels \in Labels \cup {NoValue}
  /\ selectionLabels \in {NoValue, "Validation"}
  /\ selected \in Candidates \cup {NoValue}
  /\ lockedCandidate \in Candidates \cup {NoValue}
  /\ firstCandidate \in Candidates \cup {NoValue}
  /\ lockHash \in {NoValue, "hash-C0", "hash-C1"}
  /\ firstHash \in {NoValue, "hash-C0", "hash-C1"}
  /\ lockCount \in 0..2
  /\ testRead \in BOOLEAN
  /\ testResult \in Outcomes \cup {NoValue}
  /\ unityEntered \in BOOLEAN

FitTrainOnly == fitLabels \in {NoValue, "Train"}
SelectValidationOnly == selectionLabels \in {NoValue, "Validation"}
TestAfterLock == testRead => lockCount >= 1
SingleStableLock ==
  /\ lockCount <= 1
  /\ (lockCount = 0 => /\ lockedCandidate = NoValue /\ lockHash = NoValue
                        /\ firstCandidate = NoValue /\ firstHash = NoValue)
  /\ (lockCount > 0 => /\ lockedCandidate \in Candidates
                        /\ selected = lockedCandidate
                        /\ lockedCandidate = firstCandidate
                        /\ lockHash = firstHash
                        /\ lockHash = Hash(lockedCandidate))
UnityStrict == unityEntered =>
  /\ testRead /\ lockCount = 1 /\ lockedCandidate = "C1"
  /\ testResult = "Better"
=============================================================================
