----------------------- MODULE AssignmentEffects -----------------------
EXTENDS Naturals, FiniteSets

CONSTANTS Fault, MaxSteps, MaxSamples

\* Fault: 0 = correct, 1 = OFF start, 2 = double arrival,
\* 3 = wrong destination, 4 = omit a taxi from the dashboard.
Taxis == {1, 2}
Zones == {1, 2}
None == 0
Statuses == {"Idle", "Moving", "Busy"}
ZeroByZone == [z \in Zones |-> 0]
ZeroLedger == [t \in Taxis |-> ZeroByZone]

VARIABLES steps, samples, policy, status, location, destination,
          starts, arrivals, offStarts, sampled,
          idleView, busyView, movingView, startView, arrivalView

vars == <<steps, samples, policy, status, location, destination,
          starts, arrivals, offStarts, sampled,
          idleView, busyView, movingView, startView, arrivalView>>

Init ==
    /\ steps = 0
    /\ samples = 0
    /\ policy = "Off"
    /\ status = [t \in Taxis |-> "Idle"]
    /\ location = [t \in Taxis |-> t]
    /\ destination = [t \in Taxis |-> None]
    /\ starts = ZeroLedger
    /\ arrivals = ZeroLedger
    /\ offStarts = 0
    /\ sampled = FALSE
    /\ idleView = ZeroByZone
    /\ busyView = ZeroByZone
    /\ movingView = ZeroByZone
    /\ startView = ZeroByZone
    /\ arrivalView = ZeroByZone

TotalAt(ledger, z) == ledger[1][z] + ledger[2][z]
TotalView(view) == view[1] + view[2]
Other(z) == CHOOSE x \in Zones: x # z

\* CommitPolicyTick changes eligibility for NEW repositioning only. It does
\* not cancel a movement already started; Advance can still complete it.
Toggle ==
    /\ steps < MaxSteps
    /\ steps' = steps + 1
    /\ policy' = IF policy = "Off" THEN "On" ELSE "Off"
    /\ UNCHANGED <<samples, status, location, destination, starts, arrivals,
                   offStarts, sampled, idleView, busyView, movingView,
                   startView, arrivalView>>

\* RecordReposition records a Start against its target, not its origin.
Start(t, z) ==
    /\ steps < MaxSteps
    /\ status[t] = "Idle"
    /\ z # location[t]
    /\ policy = "On" \/ Fault = 1
    /\ steps' = steps + 1
    /\ status' = [status EXCEPT ![t] = "Moving"]
    /\ location' = [location EXCEPT ![t] = None]
    /\ destination' = [destination EXCEPT ![t] = z]
    /\ starts' = [starts EXCEPT ![t][z] = @ + 1]
    /\ offStarts' = offStarts + IF policy = "Off" THEN 1 ELSE 0
    /\ UNCHANGED <<samples, policy, arrivals, sampled, idleView, busyView,
                   movingView, startView, arrivalView>>

\* Advance completes an existing trip even while the policy is OFF.
\* The two arrival mutations deliberately corrupt the recorded outcome.
Arrival(t) ==
    /\ steps < MaxSteps
    /\ status[t] = "Moving"
    /\ LET z == IF Fault = 3 THEN Other(destination[t]) ELSE destination[t]
           n == IF Fault = 2 THEN 2 ELSE 1
       IN /\ status' = [status EXCEPT ![t] = "Idle"]
          /\ location' = [location EXCEPT ![t] = z]
          /\ destination' = [destination EXCEPT ![t] = None]
          /\ arrivals' = [arrivals EXCEPT ![t][z] = @ + n]
    /\ steps' = steps + 1
    /\ UNCHANGED <<samples, policy, starts, offStarts, sampled, idleView,
                   busyView, movingView, startView, arrivalView>>

\* The simulator assigns service only to an idle taxi, never a moving one.
\* Service is abstracted as idle -> busy -> idle at the same zone.
Assign(t) ==
    /\ steps < MaxSteps
    /\ status[t] = "Idle"
    /\ status' = [status EXCEPT ![t] = "Busy"]
    /\ steps' = steps + 1
    /\ UNCHANGED <<samples, policy, location, destination, starts, arrivals,
                   offStarts, sampled, idleView, busyView, movingView,
                   startView, arrivalView>>

CompleteService(t) ==
    /\ steps < MaxSteps
    /\ status[t] = "Busy"
    /\ status' = [status EXCEPT ![t] = "Idle"]
    /\ steps' = steps + 1
    /\ UNCHANGED <<samples, policy, location, destination, starts, arrivals,
                   offStarts, sampled, idleView, busyView, movingView,
                   startView, arrivalView>>

\* SampleDashboard takes a point-in-time partition of the actual fleet and
\* location-keyed RecordReposition totals. A snapshot may later be stale.
\* Fault 4 intentionally leaves taxi 2 out of the fleet partition.
Sample ==
    /\ steps < MaxSteps
    /\ samples < MaxSamples
    /\ LET included == IF Fault = 4 THEN {1} ELSE Taxis
       IN /\ idleView' = [z \in Zones |->
                Cardinality({t \in included: status[t] = "Idle" /\ location[t] = z})]
          /\ busyView' = [z \in Zones |->
                Cardinality({t \in included: status[t] = "Busy" /\ location[t] = z})]
          /\ movingView' = [z \in Zones |->
                Cardinality({t \in included: status[t] = "Moving" /\ destination[t] = z})]
    /\ startView' = [z \in Zones |-> TotalAt(starts, z)]
    /\ arrivalView' = [z \in Zones |-> TotalAt(arrivals, z)]
    /\ sampled' = TRUE
    /\ samples' = samples + 1
    /\ steps' = steps + 1
    /\ UNCHANGED <<policy, status, location, destination, starts, arrivals,
                   offStarts>>

Next ==
    \/ Toggle
    \/ \E t \in Taxis, z \in Zones: Start(t, z)
    \/ \E t \in Taxis: Arrival(t)
    \/ \E t \in Taxis: Assign(t)
    \/ \E t \in Taxis: CompleteService(t)
    \/ Sample

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ Fault \in 0..4
    /\ MaxSteps \in Nat /\ MaxSamples \in Nat
    /\ steps \in 0..MaxSteps
    /\ samples \in 0..MaxSamples
    /\ policy \in {"Off", "On"}
    /\ status \in [Taxis -> Statuses]
    /\ location \in [Taxis -> Zones \cup {None}]
    /\ destination \in [Taxis -> Zones \cup {None}]
    /\ starts \in [Taxis -> [Zones -> 0..MaxSteps]]
    /\ arrivals \in [Taxis -> [Zones -> 0..(2 * MaxSteps)]]
    /\ offStarts \in 0..MaxSteps
    /\ sampled \in BOOLEAN
    /\ idleView \in [Zones -> 0..2]
    /\ busyView \in [Zones -> 0..2]
    /\ movingView \in [Zones -> 0..2]
    /\ startView \in [Zones -> 0..(2 * MaxSteps)]
    /\ arrivalView \in [Zones -> 0..(4 * MaxSteps)]

\* Every physical taxi is exactly idle in a zone, busy in service at a
\* zone, or moving toward one destination. No taxi is unaccounted for.
PhysicalAccounting ==
    \A t \in Taxis:
        IF status[t] = "Moving"
        THEN /\ location[t] = None /\ destination[t] \in Zones
        ELSE /\ location[t] \in Zones /\ destination[t] = None

\* Per taxi AND destination, the unmatched Start is exactly the active trip.
\* Thus an arrival cannot be duplicated, invented, or credited elsewhere.
MovementLedger ==
    \A t \in Taxis, z \in Zones:
        starts[t][z] = arrivals[t][z] +
            IF status[t] = "Moving" /\ destination[t] = z THEN 1 ELSE 0

OffNoStarts == offStarts = 0

FleetAccounting ==
    sampled => TotalView(idleView) + TotalView(busyView) +
               TotalView(movingView) = Cardinality(Taxis)

\* Action-level checks complement the ledger: no new movement while OFF,
\* no service assignment to a moving taxi, and a completed movement lands
\* at its previously active destination even if OFF was toggled meanwhile.
MovementStep ==
    \A t \in Taxis:
        /\ (status[t] # "Moving" /\ status'[t] = "Moving") =>
              /\ status[t] = "Idle" /\ policy = "On"
        /\ (status[t] = "Moving" /\ status'[t] = "Busy") => FALSE
        /\ (status[t] = "Moving" /\ status'[t] = "Idle") =>
              location'[t] = destination[t]

MovementSafety == [][MovementStep]_vars
=============================================================================
