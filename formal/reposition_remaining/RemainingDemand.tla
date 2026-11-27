---- MODULE RemainingDemand ----
EXTENDS Integers
CONSTANTS Gate, Boundary
Pairs == 1..2
Buckets == 1..6
Threshold == 8

\* Each profile lists ETAs, minutes left, two independent bucket vectors,
\* then destination idle and inbound in cents (100 = one taxi).
Profile(e, left, a, b, idle, inbound) ==
    [eta |-> e, left |-> left, demand |-> <<a,b>>,
     idle |-> idle, inbound |-> inbound]
Early == <<500,0,0,0,0,0>>
Exact == <<0,0,0,0,0,208>>
Below == <<0,0,0,0,0,207>>
Fallback == Profile(<<1,25>>,30,Early,Exact,100,100)
NormalInputs == {Fallback,
    Profile(<<0,25>>,30,Early,Exact,100,100),
    Profile(<<1,25>>,30,Early,Below,100,100)}
\* Integer just-after samples; the cap and time-left checks are separate.
BoundaryInputs == {Fallback} \cup
    {Profile(<<e,25>>,left,Exact,Below,100,100) :
        e \in {0,5,6,10,11,24,25,26,30,31}, left \in {24,25,30,31}}

VARIABLES input, on, queued, phase, started
vars == <<input,on,queued,phase,started>>
Init ==
    /\ input \in (IF Boundary THEN BoundaryInputs ELSE NormalInputs)
    /\ on \in (IF Boundary THEN {TRUE} ELSE BOOLEAN)
    /\ queued \in (IF Boundary THEN {FALSE} ELSE BOOLEAN)
    /\ phase = "ready"
    /\ started = {}

Included(i) == {j \in Buckets : input.eta[i] <= 5*(j-1)}
Whole(i,j) == IF j \in Included(i) THEN input.demand[i][j] ELSE 0
Residual(i) == Whole(i,1) + Whole(i,2) + Whole(i,3)
             + Whole(i,4) + Whole(i,5) + Whole(i,6)
             - input.idle - input.inbound
WithinBudget(i) == input.eta[i] <= 30 /\ input.eta[i] <= input.left
\* Candidates are already feasible and ordered by the upstream policy.
BudgetChoices == IF on /\ ~queued THEN {i \in Pairs : WithinBudget(i)} ELSE {}
First(S) == {i \in S : \A j \in S : i <= j}
PolicyTick ==
    /\ phase = "ready"
    /\ started' = First({i \in BudgetChoices : ~Gate \/ Residual(i) >= Threshold})
    /\ phase' = "decided"
    /\ UNCHANGED <<input,on,queued>>
Finished == phase = "decided" /\ UNCHANGED vars
Next == PolicyTick \/ Finished
Spec == Init /\ [][Next]_vars

RemainingDemandRequired == \A i \in started : Residual(i) >= Threshold
AtMostOneStart == started \in {{}, {1}, {2}}
OffOrQueueBlocks == (~on \/ queued) => started = {}
EtaStartWithinBudget == \A i \in started : WithinBudget(i)
FirstAcceptedOrNone ==
    started = (IF phase = "ready" THEN {} ELSE
        First({i \in BudgetChoices : Residual(i) >= Threshold}))
FallbackDecision ==
    (phase = "decided" /\ on /\ ~queued /\ input = Fallback) => started = {2}
====
