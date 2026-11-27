------------------------------- MODULE GpsLag -------------------------------
EXTENDS Integers, Sequences

\* One cell, with observations available for three consecutive covered hours.
\* Missing is not the observed count zero. Geometry, outages, lag_24h and
\* rolling features are deliberately outside this model.
CONSTANT UseCurrent

Missing == -1
Counts == {0, 1}
LastHour == 3

VARIABLES hour, stage, observed, history, lag, publishedFrom

vars == <<hour, stage, observed, history, lag, publishedFrom>>

Init ==
    /\ hour = 1
    /\ stage = "ready"
    /\ observed = Missing
    /\ history = <<>>
    /\ lag = Missing
    /\ publishedFrom = 0

\* Choosing a count records the current hour but does not commit it to history.
LoadObserved(count) ==
    /\ stage = "ready"
    /\ hour <= LastHour
    /\ count \in Counts
    /\ observed' = count
    /\ stage' = "loaded"
    /\ UNCHANGED <<hour, history, lag, publishedFrom>>

\* publishedFrom identifies the source hour; 0 denotes missing history.
Publish ==
    /\ stage = "loaded"
    /\ lag' = IF UseCurrent THEN observed
              ELSE IF Len(history) = 0 THEN Missing
              ELSE history[Len(history)]
    /\ publishedFrom' = IF UseCurrent THEN hour ELSE Len(history)
    /\ stage' = "published"
    /\ UNCHANGED <<hour, observed, history>>

\* Only after publication does the current count become previous history.
Advance ==
    /\ stage = "published"
    /\ history' = Append(history, observed)
    /\ hour' = hour + 1
    /\ stage' = IF hour = LastHour THEN "done" ELSE "ready"
    /\ observed' = Missing
    /\ lag' = Missing
    /\ publishedFrom' = 0

Finished ==
    /\ stage = "done"
    /\ UNCHANGED vars

Next ==
    \/ \E count \in Counts : LoadObserved(count)
    \/ Publish
    \/ Advance
    \/ Finished

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ UseCurrent \in BOOLEAN
    /\ hour \in 1..(LastHour + 1)
    /\ stage \in {"ready", "loaded", "published", "done"}
    /\ observed \in Counts \cup {Missing}
    /\ history \in Seq(Counts)
    /\ Len(history) = hour - 1
    /\ lag \in Counts \cup {Missing}
    /\ publishedFrom \in 0..LastHour
    /\ (stage = "done") <=> (hour = LastHour + 1)
    /\ IF stage \in {"ready", "done"}
       THEN observed = Missing
       ELSE observed \in Counts
    /\ stage # "published" => /\ lag = Missing /\ publishedFrom = 0

\* The source check detects current-hour consumption even when both counts
\* happen to be equal. The value check independently uses committed history.
LagIsPreviousHour ==
    stage = "published" =>
        /\ publishedFrom < hour
        /\ publishedFrom = Len(history)
        /\ lag = IF Len(history) = 0 THEN Missing ELSE history[Len(history)]

=============================================================================
