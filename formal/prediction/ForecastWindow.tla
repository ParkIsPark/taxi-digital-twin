------------------------ MODULE ForecastWindow ------------------------
EXTENDS Naturals, Integers, Sequences

\* Slots are five-minute bucket starts. The observation at issue i ends
\* at i, so the first predicted bucket starts at i, not at i + 1.
CONSTANT UseCrossing

Slots == 0..20
ValidationStart == 7
TestStart == 14
WindowLength == 6

Fold(i) ==
    IF i < ValidationStart THEN "train"
    ELSE IF i < TestStart THEN "validation"
    ELSE "test"

TargetSlots(i) == <<i, i + 1, i + 2, i + 3, i + 4, i + 5>>
\* The k-th bucket ends k slots after issue: horizons 5, 10, ..., 30.
HorizonMinutes(k) == 5 * k
SpanExists(i) == i + WindowLength - 1 \in Slots
SameFold(i) ==
    \A k \in 0..(WindowLength - 1): Fold(i + k) = Fold(i)
Eligible(i) == SpanExists(i) /\ SameFold(i)
MayAccept(i) == SpanExists(i) /\ (UseCrossing \/ SameFold(i))

VARIABLES stage, issue, targets, accepted
vars == <<stage, issue, targets, accepted>>

Init ==
    /\ stage = "ready"
    /\ issue = -1
    /\ targets = <<>>
    /\ accepted = FALSE

\* Choose exactly one issue per execution; no enumeration loop is needed.
ChooseIssue ==
    /\ stage = "ready"
    /\ \E i \in Slots:
        /\ issue' = i
        /\ stage' = "chosen"
        /\ UNCHANGED <<targets, accepted>>

AcceptIssue ==
    /\ stage = "chosen"
    /\ MayAccept(issue)
    /\ stage' = "accepted"
    /\ targets' = TargetSlots(issue)
    /\ accepted' = TRUE
    /\ UNCHANGED issue

RejectIssue ==
    /\ stage = "chosen"
    /\ ~MayAccept(issue)
    /\ stage' = "rejected"
    \* Retain the requested target starts even when some do not exist.
    /\ targets' = TargetSlots(issue)
    /\ accepted' = FALSE
    /\ UNCHANGED issue

Finished ==
    /\ stage \in {"accepted", "rejected"}
    /\ UNCHANGED vars

Next == ChooseIssue \/ AcceptIssue \/ RejectIssue \/ Finished
Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ stage \in {"ready", "chosen", "accepted", "rejected"}
    /\ issue \in {-1} \cup Slots
    /\ targets \in {<<>>} \cup {TargetSlots(i) : i \in Slots}
    /\ accepted \in BOOLEAN
    /\ accepted = (stage = "accepted")

\* Separate membership invariant: the crossing mutation must violate this.
AcceptedSameFold ==
    accepted => \A k \in 1..WindowLength:
        Fold(targets[k]) = Fold(issue)

AcceptedFullWindow ==
    accepted =>
        /\ Len(targets) = WindowLength
        /\ \A k \in 1..WindowLength:
            /\ targets[k] = issue + k - 1
            /\ targets[k] \in Slots

\* Once decided, a fully fitting window must not be discarded.
EligibleAccepted ==
    stage \in {"accepted", "rejected"} /\ Eligible(issue) => accepted

=============================================================================
