------------------------- MODULE CausalInputs -------------------------
EXTENDS Integers

CONSTANT AllowFutureLeak

\* Concrete Loop7: h is 0..5; recent sources are t-24..t-1,
\* and the matching seasonal sources are t+h-288 and t+h-2016.
\* This finite abstraction uses H=2 (offsets 0..1), two recent slots,
\* day lag 2 >= H, and week lag 4 > day lag. The inequalities retain
\* the causal boundary; the numbers do not represent real periods.
H == 2
RecentCount == 2
DayLag == 2
WeekLag == 4
MaxIssue == 4
Horizons == 0..(H - 1)
Slots == 0..MaxIssue
\* Slot 1 is missing, while negative indices and indices outside Slots
\* do not exist. Availability does not itself authorize a future read.
Available == Slots \ {1}

RecentFeatures == {<<"recent", r>> : r \in 1..RecentCount}
DayFeatures == {<<"day", h>> : h \in Horizons}
WeekFeatures == {<<"week", h>> : h \in Horizons}
NormalFeatures == RecentFeatures \cup DayFeatures \cup WeekFeatures
TargetFeatures == {<<"target", h>> : h \in Horizons}
NoFeature == <<"none", 0>>

FeatureSource(t, f) ==
    CASE f[1] = "recent" -> t - f[2]
      [] f[1] = "day" -> t + f[2] - DayLag
      [] f[1] = "week" -> t + f[2] - WeekLag
      [] f[1] = "target" -> t + f[2]

Readable(t, s) == s \in Available /\ s < t
CalendarFor(t) == {t + h : h \in Horizons}

VARIABLES stage, issue, feature, source, status, reads, calendar
vars == <<stage, issue, feature, source, status, reads, calendar>>

Init ==
    /\ stage = "ready"
    /\ issue = -1
    /\ feature = NoFeature
    /\ source = -5
    /\ status = "pending"
    /\ reads = {}
    /\ calendar = {}

\* Choose one origin, then examine one arbitrary feature. This covers
\* every feature without enumerating an exponentially large vector.
ChooseIssue ==
    /\ stage = "ready"
    /\ \E t \in Slots:
        /\ issue' = t
        /\ calendar' = CalendarFor(t)
        /\ stage' = "chosen"
        /\ UNCHANGED <<feature, source, status, reads>>

AssembleHistory ==
    /\ stage = "chosen"
    /\ \E f \in NormalFeatures:
        /\ feature' = f
        /\ source' = FeatureSource(issue, f)
        /\ IF Readable(issue, FeatureSource(issue, f))
              THEN /\ status' = "observed"
                   /\ reads' = {FeatureSource(issue, f)}
              ELSE /\ status' = "masked"
                   /\ reads' = {}
        /\ stage' = "assembled"
        /\ UNCHANGED <<issue, calendar>>

\* Mutation: present a target as an observed historical lag. Restrict it
\* to an existing, nonmissing slot so only causality, not availability,
\* is violated. With issue 0 this takes just two transitions from Init.
InjectFutureLag ==
    /\ AllowFutureLeak
    /\ stage = "chosen"
    /\ \E f \in TargetFeatures:
        /\ FeatureSource(issue, f) \in Available
        /\ feature' = f
        /\ source' = FeatureSource(issue, f)
        /\ status' = "observed"
        /\ reads' = {FeatureSource(issue, f)}
        /\ stage' = "assembled"
        /\ UNCHANGED <<issue, calendar>>

Finished ==
    /\ stage = "assembled"
    /\ UNCHANGED vars

Next == ChooseIssue \/ AssembleHistory \/ InjectFutureLag \/ Finished
Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ stage \in {"ready", "chosen", "assembled"}
    /\ issue \in {-1} \cup Slots
    /\ feature \in {NoFeature} \cup NormalFeatures \cup TargetFeatures
    /\ source \in -5..(MaxIssue + H - 1)
    /\ status \in {"pending", "observed", "masked"}
    /\ reads \subseteq Slots
    /\ calendar \subseteq 0..(MaxIssue + H - 1)
    /\ (stage = "ready") = (issue = -1)
    /\ (stage = "assembled") = (status # "pending")

\* Calendar is known for every target, even when demand is missing; it
\* is represented separately and never contributes to demand reads.
CalendarAvailable ==
    IF stage = "ready" THEN calendar = {}
    ELSE calendar = CalendarFor(issue)

MissingNeverRead ==
    /\ reads \subseteq Available
    /\ status = "masked" => reads = {}
    /\ stage = "assembled" /\ source \notin Available => source \notin reads

NoFutureRead == \A s \in reads: s < issue

\* The normal action must use the prescribed index and must mask rather
\* than access every unavailable source. The mutation is excluded here
\* so its intended failure is specifically NoFutureRead.
AssemblyCorrect ==
    stage = "assembled" /\ feature \in NormalFeatures =>
        /\ source = FeatureSource(issue, feature)
        /\ IF Readable(issue, source)
              THEN /\ status = "observed"
                   /\ reads = {source}
              ELSE /\ status = "masked"
                   /\ reads = {}

=============================================================================
