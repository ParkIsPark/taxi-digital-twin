--------------------------- MODULE TaxiDispatch ---------------------------
EXTENDS Naturals, FiniteSets, Sequences

CONSTANTS Calls, Taxis, Fault

VARIABLES phase, waiting, active, boarded

vars == <<phase, waiting, active, boarded>>

Init ==
    /\ phase = [call \in Calls |-> "not_requested"]
    /\ waiting = <<>>
    /\ active = {}
    /\ boarded = {}

Request(call) ==
    /\ phase[call] = "not_requested"
    /\ \A earlier \in Calls : earlier < call => phase[earlier] # "not_requested"
    /\ phase' = [phase EXCEPT ![call] = "requested"]
    /\ waiting' = Append(waiting, call)
    /\ UNCHANGED <<active, boarded>>

IsIdle(taxi) == ~(\E pair \in active : pair[2] = taxi)

Assign(taxi) ==
    /\ waiting # <<>>
    /\ IsIdle(taxi) \/ Fault = "busy-taxi"
    /\ LET call == Head(waiting) IN
        /\ phase' = [phase EXCEPT ![call] = "assigned"]
        /\ active' = active \cup {<<call, taxi>>}
    /\ waiting' = IF Fault = "keep-in-queue" THEN waiting ELSE Tail(waiting)
    /\ UNCHANGED boarded

ArriveAtPickup(call) ==
    /\ phase[call] = "assigned"
    /\ \E taxi \in Taxis : <<call, taxi>> \in active
    /\ phase' = [phase EXCEPT ![call] = "boarding"]
    /\ UNCHANGED <<waiting, active, boarded>>

Pickup(call) ==
    /\ phase[call] = "boarding"
    /\ phase' = [phase EXCEPT ![call] = "picked_up"]
    /\ boarded' = boarded \cup {call}
    /\ UNCHANGED <<waiting, active>>

Dropoff(call) ==
    /\ phase[call] = "picked_up"
       \/ (Fault = "skip-pickup" /\ phase[call] = "assigned")
    /\ phase' = [phase EXCEPT ![call] = "dropped_off"]
    /\ active' = IF Fault = "hold-after-dropoff"
                 THEN active
                 ELSE {pair \in active : pair[1] # call}
    /\ UNCHANGED <<waiting, boarded>>

Finished ==
    /\ \A call \in Calls : phase[call] = "dropped_off"
    /\ UNCHANGED vars

Next ==
    \/ \E call \in Calls : Request(call)
    \/ \E taxi \in Taxis : Assign(taxi)
    \/ \E call \in Calls : ArriveAtPickup(call)
    \/ \E call \in Calls : Pickup(call)
    \/ \E call \in Calls : Dropoff(call)
    \/ Finished

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ phase \in [Calls -> {"not_requested", "requested", "assigned", "boarding",
                           "picked_up", "dropped_off"}]
    /\ Len(waiting) <= Cardinality(Calls)
    /\ active \subseteq Calls \X Taxis
    /\ boarded \subseteq Calls

FifoQueue ==
    /\ {waiting[i] : i \in DOMAIN waiting} = {call \in Calls : phase[call] = "requested"}
    /\ \A i, j \in DOMAIN waiting : i < j => waiting[i] < waiting[j]

OneTaxiPerCall ==
    \A call \in Calls : Cardinality({pair \in active : pair[1] = call}) <= 1

OneCallPerTaxi ==
    \A taxi \in Taxis : Cardinality({pair \in active : pair[2] = taxi}) <= 1

DropoffRequiresPickup ==
    \A call \in Calls : phase[call] = "dropped_off" => call \in boarded

ActiveMatchesPhase ==
    \A call \in Calls :
        (\E taxi \in Taxis : <<call, taxi>> \in active)
            <=> phase[call] \in {"assigned", "boarding", "picked_up"}

AllowedStages == {"not_requested", "requested", "assigned", "boarding",
                  "picked_up", "dropped_off"}

NextStage == [s \in AllowedStages |->
    CASE s = "not_requested" -> "requested"
      [] s = "requested" -> "assigned"
      [] s = "assigned" -> "boarding"
      [] s = "boarding" -> "picked_up"
      [] s = "picked_up" -> "dropped_off"
      [] OTHER -> "dropped_off"]

StagesInOrder ==
    [] [\A call \in Calls : phase'[call] \in {phase[call], NextStage[phase[call]]}]_vars

=============================================================================
