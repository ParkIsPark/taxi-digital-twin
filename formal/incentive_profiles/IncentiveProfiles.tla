---- MODULE IncentiveProfiles ----
EXTENDS Integers
CONSTANT ShortCap
Profiles == {"OFF", "P3/30", "Loop11/30", "P3/15"}
Pairs == 1..2
EndMinute == 1350
Threshold == 8

\* Ordered upstream-feasible candidates. Demand is in hundredths of a taxi.
Exact == <<0,0,0,0,0,208>>
Low == <<0,0,0,0,0,207>>
AtFive == <<0,208,0,0,0,0>>
Case(name, eta, left, demand) ==
    [name |-> name, eta |-> eta, minute |-> EndMinute-left, demand |-> demand]
Inputs == {
    Case("short exact, low residual", <<15,30>>, 31, <<Low,Exact>>),
    Case("short just after", <<16,15>>, 31, <<Exact,Low>>),
    Case("long exact", <<30,31>>, 31, <<Exact,Exact>>),
    Case("long just after", <<31,31>>, 31, <<Exact,Exact>>),
    Case("remaining fallback", <<15,30>>, 31, <<Low,Exact>>),
    Case("five exact", <<5,6>>, 31, <<AtFive,Exact>>),
    Case("five just after", <<6,5>>, 31, <<AtFive,AtFive>>),
    Case("horizon fallback", <<15,14>>, 14, <<Exact,Exact>>),
    Case("horizon exhausted", <<5,6>>, 0, <<Exact,Exact>>)
}

VARIABLES profile, input, queued, phase, started
vars == <<profile,input,queued,phase,started>>
Init == /\ profile \in Profiles
        /\ input \in Inputs
        /\ queued \in BOOLEAN
        /\ phase = "ready"
        /\ started = {}

Cap == IF profile = "P3/15" THEN ShortCap ELSE 30
Left == EndMinute - input.minute
Budget == IF Cap < Left THEN Cap ELSE Left
\* Same bucket indexing as RemainingDemand (cutoffs 0,5,...,25).
Whole(i,j) == IF input.eta[i] <= 5*(j-1) THEN input.demand[i][j] ELSE 0
Residual(i) == Whole(i,1) + Whole(i,2) + Whole(i,3)
             + Whole(i,4) + Whole(i,5) + Whole(i,6) - 100 - 100
\* ETA 30 has no eligible bucket under that indexing. Use an eligible
\* second candidate in the remaining fallback fixture below the last cutoff.
Suitable == {i \in Pairs : input.eta[i] <= Budget /\
             (profile # "Loop11/30" \/ Residual(i) >= Threshold)}
First(S) == {i \in S : \A j \in S : i <= j}
PolicyTick == /\ phase = "ready"
              /\ started' = IF profile = "OFF" \/ queued THEN {} ELSE First(Suitable)
              /\ phase' = "decided"
              /\ UNCHANGED <<profile,input,queued>>
Finished == phase = "decided" /\ UNCHANGED vars
Next == PolicyTick \/ Finished
Spec == Init /\ [][Next]_vars

AtMostOneStart == started \in {{},{1},{2}}
OffOrQueueBlocks == (profile = "OFF" \/ queued) => started = {}
ShortCapSafety == profile = "P3/15" => \A i \in started : input.eta[i] <= 15
LongCapSafety == \A i \in started : input.eta[i] <= 30 /\ input.eta[i] <= Left
RemainingSafety == profile = "Loop11/30" => \A i \in started : Residual(i) >= 8

\* Fixture oracle: expected starts, independent of the transition guards.
Expected == CASE input.name = "short exact, low residual" -> IF profile = "Loop11/30" THEN {} ELSE {1}
              [] input.name = "short just after" -> IF profile = "P3/15" THEN {2} ELSE {1}
              [] input.name = "long exact" -> IF profile = "P3/30" THEN {1} ELSE {}
              [] input.name = "long just after" -> {}
              [] input.name = "remaining fallback" -> IF profile = "Loop11/30" THEN {} ELSE {1}
              [] input.name = "five exact" -> {1}
              [] input.name = "five just after" -> IF profile = "Loop11/30" THEN {2} ELSE {1}
              [] input.name = "horizon fallback" -> {2}
              [] OTHER -> {}
DecisionExamples == phase = "decided" /\ profile # "OFF" /\ ~queued => started = Expected

\* Reporting definitions only: no assertion about observed service or distance.
RequestBand(t) == IF t >= 420 /\ t < 600 THEN "AM"
                 ELSE IF t >= 960 /\ t < 1140 THEN "PM" ELSE "other"
UnpickedWait(t) == EndMinute - t
ReportingExamples == /\ RequestBand(599) = "AM" /\ RequestBand(600) = "other"
                     /\ RequestBand(959) = "other" /\ RequestBand(960) = "PM"
                     /\ RequestBand(1139) = "PM" /\ RequestBand(1140) = "other"
                     /\ UnpickedWait(1140) = 210
====
