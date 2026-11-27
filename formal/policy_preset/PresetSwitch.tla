--------------------------- MODULE PresetSwitch ---------------------------
EXTENDS Naturals

CONSTANTS MUTATE, MaxEvents

Presets == 0..3
None == 4

VARIABLES interactive, initial, active, pending, lastDecision,
          servicePreset, repositionPreset, moveStarted, events

vars == <<interactive, initial, active, pending, lastDecision,
          servicePreset, repositionPreset, moveStarted, events>>

\* An experiment is running at initialization. InitialPreset and run mode
\* are chosen nondeterministically; no policy decision has yet occurred.
Init ==
    /\ interactive \in BOOLEAN
    /\ initial \in Presets
    /\ active = initial
    /\ pending = None
    /\ lastDecision = None
    /\ servicePreset = None
    /\ repositionPreset = None
    /\ moveStarted = FALSE
    /\ events = 0

\* Repeated selections replace the pending value. MUTATE deliberately
\* removes the decision-boundary guard by also applying it immediately.
SelectPreset ==
    /\ events < MaxEvents
    /\ interactive
    /\ \E selection \in Presets:
        /\ pending' = selection
        /\ active' = IF MUTATE THEN selection ELSE active
    /\ events' = events + 1
    /\ UNCHANGED <<interactive, initial, lastDecision, servicePreset,
                   repositionPreset, moveStarted>>

\* The tick sends the committed preset to the service. A move is possible
\* only for a non-OFF preset, and is nondeterministic because queue, fleet,
\* demand, and route eligibility are outside this abstraction. The recorded
\* move preset describes a new move at this tick, not an existing trip.
PolicyTick ==
    /\ events < MaxEvents
    /\ LET chosen == IF pending = None THEN active ELSE pending
       IN /\ active' = chosen
          /\ pending' = None
          /\ lastDecision' = chosen
          /\ servicePreset' = chosen
          /\ moveStarted' \in IF chosen = 0 THEN {FALSE} ELSE BOOLEAN
          /\ repositionPreset' = IF moveStarted' THEN chosen ELSE None
    /\ events' = events + 1
    /\ UNCHANGED <<interactive, initial>>

\* The bound is on observed user selections and policy ticks. Existing
\* drives and trip completion are outside the model, not cancelled by OFF.
Finished ==
    /\ events = MaxEvents
    /\ UNCHANGED vars

Next == SelectPreset \/ PolicyTick \/ Finished
Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ interactive \in BOOLEAN
    /\ initial \in Presets
    /\ active \in Presets
    /\ pending \in Presets \cup {None}
    /\ lastDecision \in Presets \cup {None}
    /\ servicePreset \in Presets \cup {None}
    /\ repositionPreset \in Presets \cup {None}
    /\ moveStarted \in BOOLEAN
    /\ events \in 0..MaxEvents

\* Until the first tick the initial preset is active; thereafter the most
\* recent tick is the only event that can establish a different active one.
NextTickOnly ==
    active = IF lastDecision = None THEN initial ELSE lastDecision

FixedRun ==
    ~interactive =>
        /\ active = initial
        /\ pending = None
        /\ lastDecision \in {None, initial}
        /\ servicePreset \in {None, initial}
        /\ repositionPreset \in {None, initial}

ServiceAgrees == servicePreset = lastDecision

OffBlocksNewMove ==
    /\ (moveStarted => /\ lastDecision # None
                       /\ lastDecision # 0
                       /\ repositionPreset = lastDecision)
    /\ (~moveStarted => repositionPreset = None)

=============================================================================
