--------------------------- MODULE MatchedPolicy ---------------------------
EXTENDS Naturals

\* Admission only: no service metric, numerical policy effect, or seven-day
\* conclusion is modeled. Two pairs are processed in order; an accepted pair
\* is checked in its own state before the variables are reset for pair 2.
CONSTANT Mutant
ASSUME Mutant \in {"Normal", "HashMismatch", "IncompleteGrid", "OneArm"}

VARIABLES pair, offStatus, policyStatus, offGrid, policyGrid,
          hashMatch, settingsMatch, offStarts, accepted, finished
vars == <<pair, offStatus, policyStatus, offGrid, policyGrid,
          hashMatch, settingsMatch, offStarts, accepted, finished>>

Statuses == {"pending", "complete", "validated"}
Grids == {"partial", "complete"}
Relations == {"unknown", "same", "different"}
Starts == {"unknown", "none", "some"}

\* A reduced two-cell grid: partial stands for one present cell, complete
\* for both present. It abstracts the real 187 x 9 uniqueness contract.
\* The two relations abstract equality of all required input hashes and all
\* shared settings respectively. Arm validation is metadata validation, not
\* a claim that the cross-arm admission conditions hold.
Init ==
  /\ pair = 1
  /\ offStatus = "pending" /\ policyStatus = "pending"
  /\ offGrid = "partial" /\ policyGrid = "partial"
  /\ hashMatch = "unknown" /\ settingsMatch = "unknown"
  /\ offStarts = "unknown"
  /\ accepted = FALSE /\ finished = FALSE

FillOff ==
  /\ ~finished /\ ~accepted /\ offStatus = "pending"
  /\ offGrid = "partial"
  /\ offGrid' = "complete"
  /\ UNCHANGED <<pair, offStatus, policyStatus, policyGrid, hashMatch,
                  settingsMatch, offStarts, accepted, finished>>

CompleteOff ==
  /\ ~finished /\ ~accepted /\ offStatus = "pending"
  /\ offStatus' = "complete"
  /\ offStarts' \in {"none", "some"}
  /\ UNCHANGED <<pair, policyStatus, offGrid, policyGrid, hashMatch,
                  settingsMatch, accepted, finished>>

ValidateOff ==
  /\ ~finished /\ ~accepted /\ offStatus = "complete"
  /\ offStatus' = "validated"
  /\ UNCHANGED <<pair, policyStatus, offGrid, policyGrid, hashMatch,
                  settingsMatch, offStarts, accepted, finished>>

\* Once OFF is validated, abstract both arms' recorded metadata comparisons.
\* Equality and inequality are nondeterministic, not assumed from validation.
ResolveMetadata ==
  /\ ~finished /\ ~accepted /\ offStatus = "validated"
  /\ hashMatch = "unknown" /\ settingsMatch = "unknown"
  /\ hashMatch' \in {"same", "different"}
  /\ settingsMatch' \in {"same", "different"}
  /\ UNCHANGED <<pair, offStatus, policyStatus, offGrid, policyGrid,
                  offStarts, accepted, finished>>

FillPolicy ==
  /\ ~finished /\ ~accepted /\ offStatus = "validated"
  /\ hashMatch # "unknown" /\ policyStatus = "pending"
  /\ policyGrid = "partial"
  /\ policyGrid' = "complete"
  /\ UNCHANGED <<pair, offStatus, policyStatus, offGrid, hashMatch,
                  settingsMatch, offStarts, accepted, finished>>

CompletePolicy ==
  /\ ~finished /\ ~accepted /\ offStatus = "validated"
  /\ hashMatch # "unknown" /\ policyStatus = "pending"
  /\ policyStatus' = "complete"
  /\ UNCHANGED <<pair, offStatus, offGrid, policyGrid, hashMatch,
                  settingsMatch, offStarts, accepted, finished>>

ValidatePolicy ==
  /\ ~finished /\ ~accepted /\ policyStatus = "complete"
  /\ policyStatus' = "validated"
  /\ UNCHANGED <<pair, offStatus, offGrid, policyGrid, hashMatch,
                  settingsMatch, offStarts, accepted, finished>>

\* Each mutant weakens exactly one admission condition. All actions and all
\* invariants are shared. In particular OneArm admits after either arm has
\* completed and been validated, not merely after it has started.
Accept ==
  /\ ~finished /\ ~accepted
  /\ IF Mutant = "OneArm"
        THEN offStatus = "validated" \/ policyStatus = "validated"
        ELSE offStatus = "validated" /\ policyStatus = "validated"
  /\ Mutant = "HashMismatch" \/ hashMatch = "same"
  /\ settingsMatch = "same"
  /\ Mutant = "IncompleteGrid" \/
       (offGrid = "complete" /\ policyGrid = "complete")
  /\ offStarts = "none"
  /\ accepted' = TRUE
  /\ UNCHANGED <<pair, offStatus, policyStatus, offGrid, policyGrid,
                  hashMatch, settingsMatch, offStarts, finished>>

Advance ==
  /\ ~finished /\ accepted /\ pair = 1
  /\ pair' = 2
  /\ offStatus' = "pending" /\ policyStatus' = "pending"
  /\ offGrid' = "partial" /\ policyGrid' = "partial"
  /\ hashMatch' = "unknown" /\ settingsMatch' = "unknown"
  /\ offStarts' = "unknown" /\ accepted' = FALSE
  /\ UNCHANGED finished

Finish ==
  /\ ~finished /\ accepted /\ pair = 2
  /\ finished' = TRUE
  /\ UNCHANGED <<pair, offStatus, policyStatus, offGrid, policyGrid,
                  hashMatch, settingsMatch, offStarts, accepted>>

\* Invalid evidence cannot be admitted or retried in this abstraction. It is
\* a terminal rejection; accepted pair 2 similarly has a terminal state.
\* Explicit stuttering avoids TLC deadlocks without inventing acceptance.
Reject ==
  /\ ~finished /\ ~accepted
  /\ offStatus = "validated" /\ policyStatus = "validated"
  /\ ~((Mutant = "HashMismatch" \/ hashMatch = "same") /\
       settingsMatch = "same" /\
       (Mutant = "IncompleteGrid" \/
         (offGrid = "complete" /\ policyGrid = "complete")) /\
       offStarts = "none")
  /\ finished' = TRUE
  /\ UNCHANGED <<pair, offStatus, policyStatus, offGrid, policyGrid,
                  hashMatch, settingsMatch, offStarts, accepted>>

Terminal == finished /\ UNCHANGED vars
Next == FillOff \/ CompleteOff \/ ValidateOff \/ ResolveMetadata \/
        FillPolicy \/ CompletePolicy \/ ValidatePolicy \/ Accept \/
        Advance \/ Finish \/ Reject \/ Terminal
Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ pair \in 1..2
  /\ offStatus \in Statuses /\ policyStatus \in Statuses
  /\ offGrid \in Grids /\ policyGrid \in Grids
  /\ hashMatch \in Relations /\ settingsMatch \in Relations
  /\ offStarts \in Starts
  /\ accepted \in BOOLEAN /\ finished \in BOOLEAN

AcceptedMatch == accepted => (hashMatch = "same" /\ settingsMatch = "same")
AcceptedGrid == accepted => (offGrid = "complete" /\ policyGrid = "complete")
AcceptedValidated == accepted =>
  (offStatus = "validated" /\ policyStatus = "validated")
AcceptedOffNoStarts == accepted => offStarts = "none"
=============================================================================
