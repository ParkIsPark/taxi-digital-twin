------------------------- MODULE IncentivePolicy -------------------------
EXTENDS Naturals, Integers

CONSTANTS StaleSupplyBypass, UncappedArithmetic

VARIABLES stage, scenario, multiplier
vars == <<stage, scenario, multiplier>>

\* Each choice represents one complete input bundle.  The three newest,
\* aligned bundles exercise 1.0, 1.4, and the 1.5 cap respectively.
InputCases == {"NewestZero", "NewestIntermediate", "NewestCap",
               "StaleSupply", "WrongPoint", "Incomplete", "Shifted"}
PositiveCases == {"NewestZero", "NewestIntermediate", "NewestCap"}
NewestTime == 2
RequiredPoint == "A"

Demand(s) == IF s = "NewestZero" THEN 0
             ELSE IF s = "NewestCap" THEN 10 ELSE 6
Idle(s) == IF s = "NewestZero" THEN 0 ELSE 2
ForecastPoint(s) == RequiredPoint
SupplyPoint(s) == IF s = "WrongPoint" THEN "B" ELSE RequiredPoint
ForecastTime(s) == NewestTime
SupplyTime(s) == IF s = "StaleSupply" THEN 1 ELSE NewestTime
ExpectedHorizons == <<NewestTime, NewestTime + 1, NewestTime + 2,
                      NewestTime + 3, NewestTime + 4, NewestTime + 5>>
Horizons(s) ==
    IF s = "Incomplete" THEN <<2, 3, 4, 5, 6>>
    ELSE IF s = "Shifted" THEN <<3, 4, 5, 6, 7, 8>>
    ELSE ExpectedHorizons

PointAndForecastReady(s) ==
    /\ ForecastPoint(s) = RequiredPoint
    /\ SupplyPoint(s) = ForecastPoint(s)
    /\ ForecastTime(s) = NewestTime
    /\ Horizons(s) = ExpectedHorizons
Ready(s) == PointAndForecastReady(s) /\ SupplyTime(s) = ForecastTime(s)

\* The stale-supply mutant changes only the publish guard, not Ready or
\* rejection.  In particular it cannot waive point or horizon checks.
PublishReady(s) ==
    PointAndForecastReady(s) /\
    (SupplyTime(s) = ForecastTime(s) \/ StaleSupplyBypass)

Gap(s) == IF Demand(s) > Idle(s) THEN Demand(s) - Idle(s) ELSE 0
CappedMultiplier(s) == 10 + (IF Gap(s) < 5 THEN Gap(s) ELSE 5)
OutputMultiplier(s) ==
    IF UncappedArithmetic THEN 10 + Gap(s) ELSE CappedMultiplier(s)

Init == /\ stage = "initial"
        /\ scenario = "None"
        /\ multiplier = 0

ChooseInput ==
    /\ stage = "initial"
    /\ \E s \in InputCases:
         /\ scenario' = s
         /\ stage' = "chosen"
         /\ UNCHANGED multiplier

Publish ==
    /\ stage = "chosen"
    /\ PublishReady(scenario)
    /\ stage' = "published"
    /\ multiplier' = OutputMultiplier(scenario)
    /\ UNCHANGED scenario

Reject ==
    /\ stage = "chosen"
    /\ ~Ready(scenario)
    /\ stage' = "rejected"
    /\ UNCHANGED <<scenario, multiplier>>

Resolve == Publish \/ Reject
Finished == /\ stage \in {"published", "rejected"}
            /\ UNCHANGED vars
Next == ChooseInput \/ Resolve \/ Finished
Spec == Init /\ [][Next]_vars /\ WF_vars(Resolve)

TypeOK ==
    /\ stage \in {"initial", "chosen", "published", "rejected"}
    /\ scenario \in InputCases \cup {"None"}
    /\ multiplier \in Nat
    /\ (stage = "initial") = (scenario = "None")
    /\ stage # "published" => multiplier = 0

PublishedReady == stage = "published" => Ready(scenario)
MultiplierBounded == stage = "published" => multiplier \in 10..15
CorrectFormula == stage = "published" => multiplier = CappedMultiplier(scenario)
EligibleResolved ==
    (stage \in {"published", "rejected"} /\ Ready(scenario))
        => stage = "published"
EligibleEventuallyPublished ==
    (stage = "chosen" /\ Ready(scenario)) ~> (stage = "published")

\* Together with ChooseInput ranging over all InputCases, this asserts that
\* exhaustive exploration includes eligible examples in all three bands.
PositiveCasesCovered ==
    /\ PositiveCases \subseteq InputCases
    /\ \A s \in PositiveCases: Ready(s)
    /\ CappedMultiplier("NewestZero") = 10
    /\ CappedMultiplier("NewestIntermediate") = 14
    /\ CappedMultiplier("NewestCap") = 15
=============================================================================
