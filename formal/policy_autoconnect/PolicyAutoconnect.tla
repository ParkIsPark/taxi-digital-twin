------------------------- MODULE PolicyAutoconnect -------------------------
EXTENDS Naturals

CONSTANTS EarlyApply, AcceptStaleReady, MaxSteps

MaxPlays == 2
Off == 0
On == 1
Presets == {Off, On}
None == 2
StartMinute == 420
Minute(n) == StartMinute + 5 * n

VARIABLES phase, generation, readyGeneration, steps, tick, pending,
          inFlight, active, confirmed, committedTick, lastCommitMove

run == <<readyGeneration, steps, tick, pending, inFlight, active,
         confirmed, committedTick, lastCommitMove>>
vars == <<phase, generation, readyGeneration, steps, tick, pending,
          inFlight, active, confirmed, committedTick, lastCommitMove>>
BlankRun == <<0, 0, 0, None, None, None, None, 0, FALSE>>

Init ==
    /\ phase = "Edit"
    /\ generation = 0
    /\ readyGeneration = 0
    /\ steps = 0
    /\ tick = 0
    /\ pending = None
    /\ inFlight = None
    /\ active = None
    /\ confirmed = None
    /\ committedTick = 0
    /\ lastCommitMove = FALSE

\* Only the eligible scene's Editor Play path is modeled. Generation is
\* the fresh directory/child ownership token; Stop retires it, not reuses it.
Play ==
    /\ phase \in {"Edit", "Stopped"}
    /\ generation < MaxPlays
    /\ phase' = "Starting"
    /\ generation' = generation + 1
    /\ UNCHANGED <<readyGeneration, steps, tick, pending, inFlight,
                   active, confirmed, committedTick, lastCommitMove>>

\* PortReady abstracts a manifest published before the port, with the
\* loopback endpoint and input hash already validated. A generation token
\* also stands for its uniquely bound session in this finite model.
PortReady(owner) ==
    /\ phase = "Starting"
    /\ IF owner = generation \/ AcceptStaleReady
       THEN /\ phase' = "Ready"
            /\ readyGeneration' = owner
            /\ UNCHANGED <<generation, steps, tick, pending, inFlight,
                           active, confirmed, committedTick, lastCommitMove>>
       ELSE UNCHANGED vars

StartupFail ==
    /\ phase = "Starting"
    /\ phase' = "Fault"
    /\ UNCHANGED <<generation, readyGeneration, steps, tick, pending, inFlight,
                   active, confirmed, committedTick, lastCommitMove>>

Stop ==
    /\ phase \in {"Starting", "Ready", "Fault"}
    /\ phase' = "Stopped"
    /\ readyGeneration' = 0
    /\ steps' = 0
    /\ tick' = 0
    /\ pending' = None
    /\ inFlight' = None
    /\ active' = None
    /\ confirmed' = None
    /\ committedTick' = 0
    /\ lastCommitMove' = FALSE
    /\ UNCHANGED generation

\* Before first confirmation the default may be selected, but not active.
ConfirmedSelection == IF confirmed # None THEN confirmed ELSE On
SelectionBaseline == IF inFlight # None THEN inFlight ELSE ConfirmedSelection
DisplayedSelection == IF pending # None THEN pending ELSE SelectionBaseline
DisplayedActive == active
ClockMinute == Minute(tick)

Select(preset) ==
    /\ phase = "Ready"
    /\ steps < MaxSteps
    /\ steps' = steps + 1
    /\ pending' = IF preset = SelectionBaseline THEN None ELSE preset
    /\ active' = IF EarlyApply THEN preset ELSE active
    /\ UNCHANGED <<phase, generation, readyGeneration, tick, inFlight,
                   confirmed, committedTick, lastCommitMove>>

\* Each capture advances to the next five-minute boundary and consumes
\* the pending choice into the request. Subsequent clicks compare against
\* that request and can queue a return to the last confirmed preset.
BoundaryTick ==
    /\ phase = "Ready"
    /\ inFlight = None
    /\ steps < MaxSteps
    /\ steps' = steps + 1
    /\ tick' = tick + 1
    /\ inFlight' = DisplayedSelection
    /\ pending' = None
    /\ UNCHANGED <<phase, generation, readyGeneration, active,
                   confirmed, committedTick, lastCommitMove>>

BoundaryResult(owner, serial, ok, session, preset, minute) ==
    /\ phase = "Ready"
    /\ inFlight # None
    /\ IF owner # generation \/ serial # tick
       THEN UNCHANGED vars
       ELSE
           /\ IF ok /\ session = readyGeneration /\ preset = inFlight
                    /\ minute = ClockMinute
              THEN /\ phase' = "Ready"
                   /\ confirmed' = preset
                   /\ committedTick' = tick
                   /\ active' = preset
                   /\ pending' = IF pending = preset THEN None ELSE pending
                   /\ inFlight' = None
                   \* Representative eligible dispatch; this records only
                   \* a new launch at this commit, not any existing trip.
                   /\ lastCommitMove' = (preset # Off)
              ELSE /\ phase' = "Fault"
                   /\ UNCHANGED <<confirmed, committedTick, active, pending,
                                  inFlight, lastCommitMove>>
           /\ UNCHANGED <<generation, readyGeneration, steps, tick>>

Receive ==
    \E owner \in 1..generation, serial \in 1..tick:
        \E ok \in BOOLEAN, session \in 1..MaxPlays,
           preset \in Presets, minute \in {Minute(n) : n \in 1..MaxSteps}:
            BoundaryResult(owner, serial, ok, session, preset, minute)

Next ==
    \/ Play
    \/ \E owner \in 1..generation: PortReady(owner)
    \/ StartupFail
    \/ Stop
    \/ \E preset \in Presets: Select(preset)
    \/ BoundaryTick
    \/ Receive
    \/ /\ phase = "Stopped"
       /\ generation = MaxPlays
       /\ UNCHANGED vars

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ phase \in {"Edit", "Starting", "Ready", "Stopped", "Fault"}
    /\ generation \in 0..MaxPlays
    /\ readyGeneration \in 0..MaxPlays
    /\ steps \in 0..MaxSteps
    /\ tick \in 0..steps
    /\ committedTick \in 0..tick
    /\ pending \in Presets \cup {None}
    /\ inFlight \in Presets \cup {None}
    /\ active \in Presets \cup {None}
    /\ confirmed \in Presets \cup {None}
    /\ lastCommitMove \in BOOLEAN

CurrentGenerationOnly ==
    /\ phase = "Ready" => readyGeneration = generation
    /\ readyGeneration # 0 => readyGeneration = generation

HeldUntilReady ==
    readyGeneration = 0 => /\ ClockMinute = StartMinute
                           /\ run = BlankRun

ConfirmBeforeApply ==
    /\ active = confirmed
    /\ (committedTick = 0) = (confirmed = None)

DisplayAgrees ==
    /\ DisplayedActive = confirmed
    /\ pending # None => /\ DisplayedSelection = pending
                         /\ pending # SelectionBaseline
    /\ (pending = None /\ inFlight # None) => DisplayedSelection = inFlight
    /\ (pending = None /\ inFlight = None) => DisplayedSelection = ConfirmedSelection

OffBlocksNewMove == lastCommitMove => confirmed = On

\* A ticket may commit only once, from the captured request; a failure
\* freezes the last confirmation, stops advancement and never substitutes
\* a fallback. Stop is the explicit operation that discards run state.
CommitAndFailureStep ==
    /\ (phase = "Ready" /\ phase' = "Ready" /\ committedTick' # committedTick) =>
          /\ inFlight \in Presets
          /\ tick > committedTick
          /\ committedTick' = tick
          /\ confirmed' = inFlight
          /\ inFlight' = None
    /\ (phase # "Stopped" /\ phase' = "Fault") => run' = run
    /\ (phase = "Fault" /\ phase' # "Stopped") => vars' = vars
    /\ (phase = "Ready" /\ phase' = "Ready" /\ committedTick' = committedTick) =>
          UNCHANGED <<confirmed, lastCommitMove>>

CommitAndFailure == [][CommitAndFailureStep]_vars
=============================================================================
