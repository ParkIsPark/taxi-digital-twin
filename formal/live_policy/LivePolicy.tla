--------------------------- MODULE LivePolicy ---------------------------
EXTENDS Naturals

CONSTANTS GuardCompleted, GuardTick, GuardIdle

ASSUME /\ GuardCompleted \in BOOLEAN
       /\ GuardTick \in BOOLEAN
       /\ GuardIdle \in BOOLEAN

\* Ticks represent five-minute intervals. At decision tick 2, only bucket 1
\* is complete; a tick of 1 on a live signal is stale.
DecisionTick == 2
CompletedTick == 1
Ticks == {CompletedTick, DecisionTick}
Modes == {"policy", "baseline"}
TaxiStates == {"idle", "assigned", "carrying"}
Stages == {"choose", "forecast", "resolve", "done"}

VARIABLES stage,
          observedBucket, supplyTick, responseTick, queuedDemand, mode, taxi,
          forecastBuilt, forecastBucket, rejected,
          incentiveIssued, incentiveSupplyTick, incentiveResponseTick,
          relocated, relocationTaxi, relocationQueue, relocationMode

vars == <<stage,
          observedBucket, supplyTick, responseTick, queuedDemand, mode, taxi,
          forecastBuilt, forecastBucket, rejected,
          incentiveIssued, incentiveSupplyTick, incentiveResponseTick,
          relocated, relocationTaxi, relocationQueue, relocationMode>>

Init ==
    /\ stage = "choose"
    /\ observedBucket = 0
    /\ supplyTick = 0
    /\ responseTick = 0
    /\ queuedDemand = FALSE
    /\ mode = "none"
    /\ taxi = "none"
    /\ forecastBuilt = FALSE
    /\ forecastBucket = 0
    /\ rejected = FALSE
    /\ incentiveIssued = FALSE
    /\ incentiveSupplyTick = 0
    /\ incentiveResponseTick = 0
    /\ relocated = FALSE
    /\ relocationTaxi = "none"
    /\ relocationQueue = FALSE
    /\ relocationMode = "none"

ChooseInputs ==
    /\ stage = "choose"
    /\ \E bucket \in Ticks, supply \in Ticks, response \in Ticks,
          queue \in BOOLEAN, selectedMode \in Modes, selectedTaxi \in TaxiStates :
         /\ observedBucket' = bucket
         /\ supplyTick' = supply
         /\ responseTick' = response
         /\ queuedDemand' = queue
         /\ mode' = selectedMode
         /\ taxi' = selectedTaxi
    /\ stage' = "forecast"
    /\ UNCHANGED <<forecastBuilt, forecastBucket, rejected,
                    incentiveIssued, incentiveSupplyTick, incentiveResponseTick,
                    relocated, relocationTaxi, relocationQueue, relocationMode>>

\* These named predicates make each independently switchable guard explicit.
CompletedGuard == ~GuardCompleted \/ observedBucket = CompletedTick
TickGuard == ~GuardTick \/ (supplyTick = DecisionTick /\ responseTick = DecisionTick)
IdleGuard == ~GuardIdle \/ taxi = "idle"

BuildForecast ==
    /\ stage = "forecast"
    /\ CompletedGuard
    /\ forecastBuilt' = TRUE
    /\ forecastBucket' = observedBucket
    /\ stage' = "resolve"
    /\ UNCHANGED <<observedBucket, supplyTick, responseTick, queuedDemand,
                    mode, taxi, rejected, incentiveIssued, incentiveSupplyTick,
                    incentiveResponseTick, relocated, relocationTaxi,
                    relocationQueue, relocationMode>>

RejectInput ==
    /\ stage = "forecast"
    /\ ~CompletedGuard
    /\ rejected' = TRUE
    /\ stage' = "done"
    /\ UNCHANGED <<observedBucket, supplyTick, responseTick, queuedDemand,
                    mode, taxi, forecastBuilt, forecastBucket, incentiveIssued,
                    incentiveSupplyTick, incentiveResponseTick, relocated,
                    relocationTaxi, relocationQueue, relocationMode>>

Resolve ==
    /\ stage = "resolve"
    /\ incentiveIssued' = TickGuard
    /\ incentiveSupplyTick' = supplyTick
    /\ incentiveResponseTick' = responseTick
    /\ relocated' = (~queuedDemand /\ TickGuard /\ mode = "policy" /\ IdleGuard)
    /\ relocationTaxi' = taxi
    /\ relocationQueue' = queuedDemand
    /\ relocationMode' = mode
    /\ stage' = "done"
    /\ UNCHANGED <<observedBucket, supplyTick, responseTick, queuedDemand,
                    mode, taxi, forecastBuilt, forecastBucket, rejected>>

Done ==
    /\ stage = "done"
    /\ UNCHANGED vars

Next == ChooseInputs \/ BuildForecast \/ RejectInput \/ Resolve \/ Done

TypeOK ==
    /\ stage \in Stages
    /\ observedBucket \in Ticks \cup {0}
    /\ supplyTick \in Ticks \cup {0}
    /\ responseTick \in Ticks \cup {0}
    /\ queuedDemand \in BOOLEAN
    /\ mode \in Modes \cup {"none"}
    /\ taxi \in TaxiStates \cup {"none"}
    /\ forecastBuilt \in BOOLEAN
    /\ forecastBucket \in Ticks \cup {0}
    /\ rejected \in BOOLEAN
    /\ incentiveIssued \in BOOLEAN
    /\ incentiveSupplyTick \in Ticks \cup {0}
    /\ incentiveResponseTick \in Ticks \cup {0}
    /\ relocated \in BOOLEAN
    /\ relocationTaxi \in TaxiStates \cup {"none"}
    /\ relocationQueue \in BOOLEAN
    /\ relocationMode \in Modes \cup {"none"}

ForecastUsesCompleted ==
    forecastBuilt => forecastBucket = CompletedTick

IncentiveUsesCurrentTick ==
    incentiveIssued =>
        /\ incentiveSupplyTick = DecisionTick
        /\ incentiveResponseTick = DecisionTick

RelocationRequiresIdle ==
    relocated => relocationTaxi = "idle"

RelocationRespectsQueueAndMode ==
    relocated => /\ ~relocationQueue
                 /\ relocationMode = "policy"
                 /\ incentiveIssued

Spec == Init /\ [][Next]_vars
=============================================================================
