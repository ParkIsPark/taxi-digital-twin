--------------------------- MODULE RepositionETA ---------------------------
EXTENDS Naturals
CONSTANTS Gate, Boundary

\* Two distinct destination/taxi pairs, in destination-then-fleet order.
\* Distinct taxis here; ETA - represented by 0 - means no feasible route.
Pairs == 1..2
None == 0
ETAs == {0, 29, 30, 31}

VARIABLES on, queued, eligible, eta, remaining, phase, started, relocating,
          inbound, assigned
vars == <<on, queued, eligible, eta, remaining, phase, started, relocating,
          inbound, assigned>>

BoundaryInputs == on /\ ~queued /\ eligible = Pairs /\ eta = <<31, 30>>
                  /\ remaining = 30
Init ==
    /\ on \in BOOLEAN
    /\ queued \in BOOLEAN
    /\ eligible \in SUBSET Pairs
    /\ eta \in [Pairs -> ETAs]
    /\ remaining \in {29, 30, 31}
    /\ Boundary => BoundaryInputs
    /\ phase = "ready"
    /\ started = {}
    /\ relocating = {}
    /\ inbound = {}
    /\ assigned = {}

Feasible == {i \in eligible : eta[i] # 0}
WithinBudget(i) == eta[i] <= 30 /\ eta[i] <= remaining
First(S) == {i \in S : \A j \in S : i <= j}
Allowed == IF on /\ ~queued THEN {i \in Feasible : WithinBudget(i)} ELSE {}

PolicyTick ==
    /\ phase = "ready"
    /\ LET choices == IF on /\ ~queued
                       THEN {i \in Feasible : ~Gate \/ WithinBudget(i)}
                       ELSE {}
       IN started' = First(choices)
    /\ relocating' = started'
    /\ inbound' = started'
    /\ phase' = "decided"
    /\ UNCHANGED <<on, queued, eligible, eta, remaining, assigned>>

\* A later request may be assigned to an available taxi, not one still
\* relocating. Completion and actual travel time are not modeled.
NextAssignment ==
    /\ phase = "decided"
    /\ assigned' \in {{}} \cup {{i} : i \in eligible \ relocating}
    /\ phase' = "done"
    /\ UNCHANGED <<on, queued, eligible, eta, remaining, started, relocating,
                   inbound>>

Finished == phase = "done" /\ UNCHANGED vars
Next == PolicyTick \/ NextAssignment \/ Finished
Spec == Init /\ [][Next]_vars

EtaStartWithinBudget == \A i \in started : WithinBudget(i)
AtMostOneStart == started \in {{}} \cup {{i} : i \in Pairs}
OffOrQueueBlocks == (~on \/ queued) => started = {}
InboundConsistent == inbound = relocating /\ relocating = started
NoAssignmentWhileRelocating == assigned \cap relocating = {}
FirstAcceptedOrNone == started = (IF phase = "ready" THEN {} ELSE First(Allowed))
BoundaryDecision == (Boundary /\ phase # "ready") => started = {2}
=============================================================================
