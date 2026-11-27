--------------------------- MODULE DecisionTrace ---------------------------
EXTENDS Naturals, Sequences, FiniteSets

(***************************************************************************
 Bounded abstraction of TaxiDemandSimulation.CommitPolicyTick, NOT a proof
 of C# execution or byte parity. One atomic transition composes two policy
 executions using the same exogenous input and, except under RankMutates,
 the same rank choice. OFF never writes
 a trace; ON observes its own commit. Two decision ticks, two target IDs and
 two fleet slots are modeled. Positions/routes, ETA calculation, numerical
 thresholds, preset concurrency, other outputs and the optional remaining
 demand filter are abstracted away; remaining demand is assumed to pass.

 Mapping: preset/queue early return; predicted demand - idle - inbound
 eligibility; multiplier, shortage, ID ordering; fleet-order source gate;
 ETA rejection continues the search; the first success starts one vehicle
 and returns. Each target has multiplier 2 and predicted demand 3, both
 source values are 1 and 0, and the integer threshold is 1. Equal target
 scores exercise the ID tie; equal vehicle eligibility exercises fleet order.
 Incoming vehicles remain moving through this two-tick horizon. Tick inputs
 are shared response/queue/gate/ETA snapshots; idle and inbound supply are
 derived separately from each run's policy state. Buckets are abstracted to
 one bit: CommitPolicyTick resets them; the trace-write mutant corrupts ON's
 reset bucket. Trace rows include no-commit ticks. This is a deliberately
 small test fixture, not a representation of all nine points or three taxis.

 Run TLC from this directory with DecisionTrace.tla and one of Normal.cfg,
 TraceMutates.cfg, RankMutates.cfg or MissingTrace.cfg. The mutant configs
 each check their intended invariant. Configs must assign DoubleCommit;
 ordinary and existing mutant configs use FALSE. Writing this file is not
 a TLC run.
***************************************************************************)
CONSTANTS TraceMutates, RankMutates, MissingTrace, DoubleCommit

Ticks == 1..2
Vehicles == 1..2
Targets == 1..2
Indices == 1..4
Scenarios == {"tie", "eta", "gate", "queue", "disabled"}

\* Entries are in ID order and, within an ID, fleet array order.
Dest(i) == IF i <= 2 THEN 1 ELSE 2
Taxi(i) == IF i = 1 \/ i = 3 THEN 1 ELSE 2

\* The ETA boolean abstracts both validity and the configured ETA limit.
\* In eta, the first pair is rejected but later pairs can succeed.
Snapshot(s) ==
  [scenario |-> s,
   preset |-> IF s = "disabled" THEN 0 ELSE 1,
   queue |-> (s = "queue"),
   sourceDemand |-> 0,
   sourceMultiplier |-> 1,
   destDemand |-> [d \in Targets |-> 3],
   destIdle |-> [d \in Targets |-> 0],
   destMultiplier |-> [d \in Targets |-> 2],
   threshold |-> 1,
   gate |-> [v \in Vehicles |-> ~(s = "gate" /\ v = 1)],
   etaOK |-> [i \in Indices |-> ~(s = "eta" /\ i = 1)]]

Idle(p) == Cardinality({v \in Vehicles : p.fleet[v] = 0})
Inbound(p, d) == Cardinality({v \in Vehicles : p.fleet[v] = d})
Shortage(p, s, d) == s.destDemand[d] - s.destIdle[d] - Inbound(p, d)

Eligible(p, s, i) ==
  /\ s.preset # 0 /\ ~s.queue
  /\ Shortage(p, s, Dest(i)) >= s.threshold
  /\ p.fleet[Taxi(i)] = 0 /\ s.gate[Taxi(i)]
  /\ s.sourceDemand < Idle(p)
  /\ s.sourceMultiplier < s.destMultiplier[Dest(i)]
  /\ s.etaOK[i]

\* Lexicographic comparator from the C# destination OrderBy chain, then
\* stable fleet order. ID and fleet indices are the modeled ordinal orders.
Better(p, s, i, j) ==
  \/ s.destMultiplier[Dest(i)] > s.destMultiplier[Dest(j)]
  \/ /\ s.destMultiplier[Dest(i)] = s.destMultiplier[Dest(j)]
     /\ Shortage(p, s, Dest(i)) > Shortage(p, s, Dest(j))
  \/ /\ s.destMultiplier[Dest(i)] = s.destMultiplier[Dest(j)]
     /\ Shortage(p, s, Dest(i)) = Shortage(p, s, Dest(j))
     /\ Dest(i) < Dest(j)
  \/ /\ Dest(i) = Dest(j) /\ Taxi(i) < Taxi(j)

Canonical(p, s) ==
  IF \E i \in Indices : Eligible(p, s, i)
  THEN CHOOSE i \in Indices :
         /\ Eligible(p, s, i)
         /\ \A j \in Indices : Eligible(p, s, j) => ~Better(p, s, j, i)
  ELSE 0

\* The rank mutant may select any eligible pair independently in each run
\* instead of the canonical first one, without changing tracing itself.
Pick(p, s, k) ==
  IF RankMutates /\ Eligible(p, s, k) THEN k ELSE Canonical(p, s)

Commit(i, t) ==
  IF i = 0 THEN <<>> ELSE <<[tick |-> t, destination |-> Dest(i), taxi |-> Taxi(i)]>>

InitialPolicy ==
  [preset |-> 0, lastMinute |-> 0, bucket |-> 0,
   fleet |-> [v \in Vehicles |-> 0],
   decisions |-> <<>>, expected |-> <<>>, starts |-> <<>>]

\* lastMinute is a bounded tick index, standing for C#'s confirmed minute.
Apply(p, s, k, t, tracing) ==
  LET i == Pick(p, s, k)
      j == IF DoubleCommit /\ i # 0 /\
                (\E candidate \in Indices :
                   Eligible(p, s, candidate) /\ Taxi(candidate) # Taxi(i))
           THEN CHOOSE candidate \in Indices :
                  Eligible(p, s, candidate) /\ Taxi(candidate) # Taxi(i)
           ELSE 0
      chosen == Commit(i, t) \o Commit(j, t)
      firstFleet == IF i = 0 THEN p.fleet
                    ELSE [p.fleet EXCEPT ![Taxi(i)] = Dest(i)]
  IN [preset |-> s.preset,
      lastMinute |-> t,
      bucket |-> IF tracing /\ TraceMutates THEN 1 ELSE 0,
      fleet |-> IF j = 0 THEN firstFleet
                ELSE [firstFleet EXCEPT ![Taxi(j)] = Dest(j)],
      decisions |-> Append(p.decisions, chosen),
      expected |-> Append(p.expected, Commit(Canonical(p, s), t)),
      starts |-> p.starts \o chosen]

VARIABLES tick, inputs, off, on, traceOff, traceOn
vars == <<tick, inputs, off, on, traceOff, traceOn>>

Init ==
  /\ tick = 0 /\ inputs = <<>>
  /\ off = InitialPolicy /\ on = InitialPolicy
  /\ traceOff = <<>> /\ traceOn = <<>>

Step(scenario, kOff, kOn) ==
  /\ tick < 2
  /\ scenario \in Scenarios /\ kOff \in Indices /\ kOn \in Indices
  /\ RankMutates \/ kOff = kOn
  /\ LET s == Snapshot(scenario)
         t == tick + 1
         nextOn == Apply(on, s, kOn, t, TRUE)
         row == [tick |-> t, snapshot |-> s,
                 commits |-> SubSeq(nextOn.starts, Len(on.starts) + 1,
                                   Len(nextOn.starts))]
     IN /\ tick' = t
        /\ inputs' = Append(inputs, s)
        /\ off' = Apply(off, s, kOff, t, FALSE)
        /\ on' = nextOn
        /\ traceOff' = traceOff
        /\ traceOn' = IF MissingTrace /\ Len(row.commits) > 0
                      THEN traceOn ELSE Append(traceOn, row)

Terminal == /\ tick = 2 /\ UNCHANGED vars
Next == (\E s \in Scenarios, kOff \in Indices, kOn \in Indices :
           Step(s, kOff, kOn)) \/ Terminal
Spec == Init /\ [][Next]_vars

RECURSIVE Flatten(_)
Flatten(xs) == IF Len(xs) = 0 THEN <<>> ELSE Head(xs) \o Flatten(Tail(xs))

TypeOK ==
  /\ tick \in 0..2 /\ Len(inputs) = tick
  /\ Len(off.decisions) = tick /\ Len(on.decisions) = tick
  /\ Len(off.expected) = tick /\ Len(on.expected) = tick
  /\ off.fleet \in [Vehicles -> 0..2] /\ on.fleet \in [Vehicles -> 0..2]
  /\ off.bucket \in 0..1 /\ on.bucket \in 0..1
  /\ off.lastMinute = tick /\ on.lastMinute = tick

\* Policy and modeled outputs, excluding only trace buffers and oracle data.
Projection(p) ==
  [preset |-> p.preset, lastMinute |-> p.lastMinute, bucket |-> p.bucket,
   fleet |-> p.fleet, decisions |-> p.decisions, starts |-> p.starts]
Noninterference == Projection(off) = Projection(on)

\* Expected is independently computed from the pre-step state and the
\* ordering comparator, not from the mutant's selected pair.
DeterministicOrder == /\ off.decisions = off.expected
                      /\ on.decisions = on.expected
AtMostOne == \A t \in 1..tick :
  /\ Len(off.decisions[t]) <= 1 /\ Len(on.decisions[t]) <= 1
TraceCorrect ==
  /\ traceOff = <<>>
  /\ Len(traceOn) = tick
  /\ \A t \in 1..tick :
       /\ traceOn[t].tick = t
       /\ traceOn[t].snapshot = inputs[t]
       /\ traceOn[t].commits = on.decisions[t]
  /\ off.starts = Flatten(off.decisions)
  /\ on.starts = Flatten(on.decisions)
=============================================================================
