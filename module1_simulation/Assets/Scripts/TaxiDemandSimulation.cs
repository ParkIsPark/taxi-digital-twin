using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using UnityEngine;

public sealed class TaxiDemandSimulation : MonoBehaviour
{
    private const int CaptureFramesPerSecond = 30;
    private const float CaptureStep = 1f / CaptureFramesPerSecond;
    private const int MaxShadowFrames = 30000;
    private const float LastRequestMinute = 22f * 60f;
    private const float EndMinute = 22f * 60f + 30f;
    private const float TaxiScale = 1.3f;
    private const float TrafficScale = 1.2f;
    private const float BoardingSeconds = 1.1f;

    [Serializable] private sealed class DecisionPoint
    {
        public string point_id;
        public int request_count, idle_taxis, inbound_taxis, rank;
        public double demand, multiplier, gap, net_shortage;
    }
    [Serializable] private sealed class DecisionFleet
    {
        public string taxi, location, active_call, reposition_destination;
        public float x, y, z;
    }
    [Serializable] private sealed class DecisionAttempt
    {
        public int rank;
        public string taxi, origin, destination, outcome;
        public string eta = "", limit = "", route_units = "";
    }
    [Serializable] private sealed class DecisionTick
    {
        public int minute, preset, waiting;
        public double minimum_shortage;
        public string outcome = "no_start";
        public DecisionPoint[] points;
        public DecisionFleet[] fleet;
        public List<DecisionAttempt> attempts = new();
        public string started_taxi = "", started_origin = "", started_destination = "";
    }

    private sealed class Vehicle
    {
        public Transform Transform;
        public DemandPoint Location;
        public float Berth;
        public Animator[] Animations;
        public DemandCall Call;
        public readonly LaneDrive Drive = new();
        public float BoardingTime;
        public bool Carrying;
        public DemandPoint RepositionDestination, RepositionOrigin;
        public int RepositionDecision;
        public double PickupUnits, RepositionUnits, CurrentRepositionUnits;
        public double RouteUnits, EtaMinutes, PhysicalSeconds, DriveClockMinutes;
        public readonly int[] CauseFrames = new int[5];
    }

    [SerializeField] private TextAsset cityPoints;
    [SerializeField] private TextAsset pointDistributions;
    [SerializeField] private Transform[] taxis;
    [SerializeField] private GameObject passengerTemplate;
    [SerializeField] private Camera cityCamera;
    [SerializeField] private int seed = 1907;
    [SerializeField] private bool weekend;
    [SerializeField, Range(0f, .02f)] private float sampleFraction = .002f;
    [SerializeField, Min(1)] private float simulationMinutesPerSecond = 5f;
    [SerializeField, Min(1)] private float vehicleSpeed = 16f;
    [SerializeField] private bool showAssignmentEffects = true;

    private readonly Queue<DemandCall> waiting = new();
    private readonly Dictionary<DemandPoint, int> waitingByPoint = new();
    private readonly List<Transform> roadUsers = new();
    private readonly JunctionTraffic junctions = new();
    private readonly List<Rect> taxiTags = new();
    private DemandPoint[] points;
    private List<DemandCall> schedule;
    private Vehicle[] fleet;
    private Vehicle focus;
    private StreamWriter log, etaCandidates, etaTrips, remainingCandidates;
    private Transform etaShadow;
    private readonly LaneDrive shadowDrive = new();
    private GUIStyle pointStyle, hudStyle, taxiTagStyle;
    private float clock = 7f * 60f;
    private double preciseClock = 7d * 60d, elapsedMinutes;
    private double MinutesPerSecond => experiment?.MinutesPerSecond ?? simulationMinutesPerSecond;
    private int nextCall, runSeed, nextTick = 425;
    private string dayType;
    private bool overview = true, finished, simulationReady;
    private TaxiPolicyLoop experiment;
#if UNITY_EDITOR
    private TaxiPolicyServiceHost serviceHost;
#endif
    private string failureDetail;
    private TaxiPolicyDashboard dashboard;
    private TaxiAssignmentEffectsPanel effectsPanel;
    private TaxiAssignmentEffectsSnapshot latestEffects;
    private Dictionary<DemandPoint, int> effectsStarted, effectsArrived;
    private DemandPoint[] effectsPoints;
    private StreamWriter effectsWriter;
    private Dictionary<DemandPoint, int> bucket;
    private int preset;
    private int? pendingPreset, lastConfirmedMinute;
    private Task<TaxiPolicyLoop.ResponsePoint[]> inFlightPolicyTick;
    private TaxiPolicyLoop.RequestPoint[] inFlightInput;
    private int inFlightCandidate, inFlightMinute;
    private int picked;
    private double unpickedRequestMinutes, pickedWaitMinutes;
    public int SpawnedCalls => nextCall;
    public int CompletedTrips { get; private set; }
    public string EventLogPath { get; private set; }
    public bool ExperimentFinished => experiment != null && finished;
    public string ExperimentFailure { get; private set; }
    public bool MovingRepositionEvidence => fleet != null && fleet.Any(v => v.RepositionDestination != null && v.CurrentRepositionUnits > 5);

    private void Start()
    {
        try
        {
            experiment = TaxiPolicyLoop.FromArguments();
#if UNITY_EDITOR
            if (experiment == null && !Application.isBatchMode && gameObject.scene.name == "TaxiDemandCity" &&
                !Environment.GetCommandLineArgs().Any(arg => arg.StartsWith("-taxiLoop", StringComparison.Ordinal)))
            {
                dashboard = new TaxiPolicyDashboard();
                serviceHost = new TaxiPolicyServiceHost();
                return;
            }
#endif
            StartSimulation();
        }
        catch (Exception failure) { FailSimulation(failure); }
    }

    private void FailSimulation(Exception failure)
    {
        ExperimentFailure = failure.ToString();
        failureDetail = failure.GetBaseException().Message;
        Debug.LogException(failure);
        try { DisposeServiceHost(); }
        catch (Exception cleanupFailure) { Debug.LogException(cleanupFailure); }
    }

    private void DisposeServiceHost()
    {
#if UNITY_EDITOR
        TaxiPolicyServiceHost host = serviceHost;
        serviceHost = null;
        host?.Dispose();
#endif
    }

    private void StartSimulation()
    {
        if (experiment != null)
        {
            preset = experiment.InitialPreset;
            dashboard ??= new TaxiPolicyDashboard();
            seed = 1907; sampleFraction = .002f;
            weekend = experiment.SimDate.DayOfWeek == DayOfWeek.Saturday || experiment.SimDate.DayOfWeek == DayOfWeek.Sunday;
            Time.captureDeltaTime = CaptureStep;
            Time.timeScale = 1f;
            if (taxis.Length != 3) throw new InvalidOperationException("Experiment requires three taxis.");
        }
        points = CityDemand.ReadPoints(cityPoints);
        dayType = weekend ? "weekend" : "weekday";
        runSeed = seed;
        schedule = experiment != null && experiment.CallsPath != null
            ? ReadCalls(experiment.CallsPath, points)
            : CityDemand.Schedule(points, pointDistributions, dayType, runSeed, sampleFraction, clock, LastRequestMinute);
        bucket = new Dictionary<DemandPoint, int>();
        foreach (DemandPoint point in points) { waitingByPoint.Add(point, 0); bucket.Add(point, 0); }
        if (experiment != null && points.Length != 9) throw new InvalidOperationException("Experiment requires nine points.");
        fleet = new Vehicle[taxis.Length];
        for (int i = 0; i < fleet.Length; i++)
        {
            DemandPoint stand = points[i * (points.Length - 1) / Mathf.Max(1, fleet.Length - 1)];
            float berth = TaxiBerth(i, fleet.Length);
            taxis[i].localScale *= TaxiScale;
            taxis[i].SetPositionAndRotation(CityLanes.CurbStop(stand, berth, false), Quaternion.LookRotation(Vector3.left));
            fleet[i] = new Vehicle { Transform = taxis[i], Location = stand, Berth = berth, Animations = taxis[i].GetComponentsInChildren<Animator>() };
        }
        SetUpTraffic();
        EventLogPath = experiment == null ? Path.Combine(Application.persistentDataPath, $"taxi-events-{Guid.NewGuid():N}.csv") : Path.Combine(experiment.DirectoryPath, "events.csv");
        if (experiment == null) Directory.CreateDirectory(Application.persistentDataPath);
        log = new StreamWriter(EventLogPath) { AutoFlush = true };
        log.WriteLine("event,call_id,request_minute,event_minute,origin,destination,passengers,taxi,day_type,seed");
        if (experiment != null && (experiment.EtaDiagnostics || experiment.MaxRepositionMinutes.HasValue))
        {
            using var settings = new StreamWriter(Path.Combine(experiment.DirectoryPath, "eta_settings.csv"));
            settings.WriteLine("sim_minutes_per_second,vehicle_speed,step_seconds,max_eta_minutes");
            settings.WriteLine(FormattableString.Invariant($"{(experiment.MinutesPerSecond?.ToString("R", CultureInfo.InvariantCulture) ?? simulationMinutesPerSecond.ToString("R", CultureInfo.InvariantCulture))},{vehicleSpeed:R},{1d / CaptureFramesPerSecond:R},{experiment.MaxRepositionMinutes:R}"));
            etaCandidates = new StreamWriter(Path.Combine(experiment.DirectoryPath, "eta_candidates.csv")) { AutoFlush = true };
            etaCandidates.WriteLine("decision_minute,taxi,origin,destination,route_units,unimpeded_eta_minutes,max_eta_minutes,decision");
            etaTrips = new StreamWriter(Path.Combine(experiment.DirectoryPath, "eta_trips.csv")) { AutoFlush = true };
            etaTrips.WriteLine("decision_minute,event_minute,taxi,origin,destination,route_units,unimpeded_eta_minutes,outcome,merge_frames,junction_frames,following_frames,route_limited_frames,regular_frames,physical_seconds,physical_nominal_minutes,drive_clock_minutes");
        }
        if (experiment?.RemainingDemandFilter == true)
        {
            remainingCandidates = new StreamWriter(Path.Combine(experiment.DirectoryPath, "remaining_demand_candidates.csv")) { AutoFlush = true };
            remainingCandidates.WriteLine("decision_minute,taxi,origin,destination,eta_minutes,included_buckets,remaining_demand,dest_idle,dest_inbound,residual,threshold,decision");
        }
        Debug.Log($"Taxi demand scheduled {schedule.Count} calls. Event CSV: {EventLogPath}");
        if (experiment != null)
        {
            effectsPoints = points.OrderBy(p => p.Id, StringComparer.Ordinal).ToArray();
            effectsStarted = points.ToDictionary(p => p, p => 0);
            effectsArrived = points.ToDictionary(p => p, p => 0);
            effectsWriter = new StreamWriter(Path.Combine(experiment.DirectoryPath, "assignment_effects.csv")) { AutoFlush = true };
            effectsWriter.WriteLine("minute,point_id,idle,started,arrived,busy,relocating,fleet,requests,unpicked,picked,mean_wait_minutes,preset");
            PublishEffects(420);
        }
        simulationReady = true;
    }

    // The scenario producer rounds request minutes to three decimals. Preserve the supplied
    // values and ordering rather than resampling or sorting them in the simulation.
    private static List<DemandCall> ReadCalls(string path, DemandPoint[] points)
    {
        var byId = points.ToDictionary(point => point.Id, StringComparer.Ordinal);
        var calls = new List<DemandCall>();
        using var reader = new StreamReader(path);
        if (reader.ReadLine()?.TrimStart('\uFEFF') != "call_id,request_minute,origin,destination,passengers")
            throw new FormatException("Unexpected taxi calls CSV header.");
        string line;
        double previous = double.NegativeInfinity;
        int lineNumber = 1;
        while ((line = reader.ReadLine()) != null)
        {
            lineNumber++;
            string[] row = line.Split(',');
            if (row.Length != 5 ||
                !int.TryParse(row[0], NumberStyles.None, CultureInfo.InvariantCulture, out int id) || id != calls.Count + 1 ||
                !double.TryParse(row[1], NumberStyles.Float, CultureInfo.InvariantCulture, out double minute) ||
                double.IsNaN(minute) || double.IsInfinity(minute) || minute < 420 || minute >= LastRequestMinute || minute < previous ||
                !byId.TryGetValue(row[2], out DemandPoint origin) || !byId.TryGetValue(row[3], out DemandPoint destination) ||
                !int.TryParse(row[4], NumberStyles.None, CultureInfo.InvariantCulture, out int passengers) || passengers <= 0)
                throw new FormatException($"Invalid taxi calls CSV row {lineNumber}.");
            float callMinute = (float)minute;
            if (callMinute >= LastRequestMinute) throw new FormatException($"Taxi calls CSV minute out of range on row {lineNumber}.");
            calls.Add(new DemandCall(callMinute, origin, destination, passengers) { Id = id });
            previous = minute;
        }
        return calls;
    }

    private void Update()
    {
        if (finished || ExperimentFailure != null) return;
        try
        {
            if (!simulationReady)
            {
#if UNITY_EDITOR
                if (serviceHost == null) return;
                experiment = serviceHost.Poll();
                if (experiment != null) StartSimulation();
#endif
                return;
            }
#if UNITY_EDITOR
            serviceHost?.CheckRunning();
#endif
            if (inFlightPolicyTick != null)
            {
                if (!inFlightPolicyTick.IsCompleted) return;
                TaxiPolicyLoop.ResponsePoint[] response = inFlightPolicyTick.GetAwaiter().GetResult();
                CommitPolicyTick(inFlightMinute, inFlightInput, inFlightCandidate, response);
                inFlightPolicyTick = null;
                inFlightInput = null;
                SampleDashboard(inFlightMinute);
                nextTick += 5;
                return;
            }
            UpdateSimulation();
        }
        catch (Exception failure) { FailSimulation(failure); }
    }

    private void UpdateSimulation()
    {
        float previousClock = clock;
        double clockDelta;
        bool sample, tick;
        if (experiment?.MinutesPerSecond != null)
        {
            // Carry the fractional frame past a tick into the next update. A tick still
            // observes its exact boundary, without discarding elapsed time each tick.
            elapsedMinutes += Time.deltaTime * MinutesPerSecond;
            double target = Math.Min(420d + elapsedMinutes, EndMinute);
            sample = nextTick <= EndMinute && target >= nextTick;
            tick = sample && nextTick <= LastRequestMinute;
            double previous = preciseClock;
            preciseClock = sample ? nextTick : target;
            clockDelta = preciseClock - previous;
            clock = (float)preciseClock;
        }
        else
        {
            float target = clock + Time.deltaTime * simulationMinutesPerSecond;
            sample = experiment != null && nextTick <= EndMinute && target >= nextTick;
            tick = sample && nextTick <= LastRequestMinute;
            clock = experiment == null ? target : Mathf.Min(sample ? nextTick : target, EndMinute);
            clockDelta = (double)clock - previousClock;
        }
        double requestClock = experiment?.MinutesPerSecond != null ? preciseClock : clock;
        while (nextCall < schedule.Count && (tick ? schedule[nextCall].Minute < requestClock : schedule[nextCall].Minute <= requestClock))
            Spawn(schedule[nextCall++]);
        foreach (Vehicle vehicle in fleet)
        {
            Advance(vehicle, clockDelta);
            foreach (Animator animation in vehicle.Animations) animation.speed = vehicle.Drive.Speed / 7f;
        }
        while (waiting.TryPeek(out DemandCall call))
        {
            Vehicle vehicle = NearestIdleTaxi(call.Origin, out LaneWaypoint[] route);
            if (vehicle == null) break;
            waiting.Dequeue(); vehicle.Call = call; vehicle.Drive.Begin(route);
            roadUsers.Add(vehicle.Transform); focus = vehicle;
            Record("assigned", call, vehicle.Transform.name);
        }
        if (sample)
        {
            if (tick)
            {
                PolicyTick(nextTick);
                if (inFlightPolicyTick != null) return;
            }
            SampleDashboard(nextTick);
            nextTick += 5;
        }
        if (experiment == null) finished = clock >= LastRequestMinute && CompletedTrips == schedule.Count;
        else if (requestClock >= EndMinute)
        {
            finished = true;
            WriteSummary();
            DisposeServiceHost();
        }
    }

    private int NextPolicyMinute
    {
        get
        {
            int minute = nextTick + (inFlightPolicyTick == null ? 0 : 5);
            return experiment != null && simulationReady && !finished &&
                ExperimentFailure == null && minute <= LastRequestMinute ? minute : 0;
        }
    }

    // A selection is committed only at the next decision boundary. In-progress drives are untouched.
    private void SelectPreset(int selection)
    {
        if (NextPolicyMinute == 0 || !experiment.Interactive ||
            selection < 0 || selection > 3 || (experiment.Mode == "baseline" && selection != 0)) return;
        int expectedPreset = inFlightPolicyTick == null ? preset : inFlightCandidate;
        pendingPreset = selection == expectedPreset ? (int?)null : selection;
    }

    internal static double MinimumShortage(int selection) => selection == 1 ? .22 : selection == 2 ? .15 : .08;

    private int Unpicked => nextCall - picked;
    private double MeanWaitMinutes => nextCall == 0 ? 0 :
        (pickedWaitMinutes + Unpicked * (double)clock - unpickedRequestMinutes) / nextCall;
    private double EmptyUnits => fleet == null ? 0 : fleet.Sum(v => v.PickupUnits + v.RepositionUnits);

    private void SampleDashboard(int minute)
    {
        dashboard.AddSample(minute, Unpicked, MeanWaitMinutes, EmptyUnits, preset);
        PublishEffects(minute);
    }

    private void PublishEffects(int minute)
    {
        if (experiment == null) return;
        int busy = fleet.Count(v => v.Call != null);
        int relocating = fleet.Count(v => v.Call == null && v.RepositionDestination != null);
        double meanWait = MeanWaitMinutes;
        var zones = new TaxiAssignmentEffectsSnapshot.Zone[effectsPoints.Length];
        for (int i = 0; i < effectsPoints.Length; i++)
        {
            DemandPoint point = effectsPoints[i];
            int idle = fleet.Count(v => v.Call == null && v.RepositionDestination == null && v.Location == point);
            int started = effectsStarted[point], arrived = effectsArrived[point];
            zones[i] = new TaxiAssignmentEffectsSnapshot.Zone(point.Id, idle, started, arrived);
            effectsWriter.WriteLine(FormattableString.Invariant($"{minute},{point.Id},{idle},{started},{arrived},{busy},{relocating},{fleet.Length},{nextCall},{Unpicked},{picked},{meanWait:R},{preset}"));
        }
        latestEffects = new TaxiAssignmentEffectsSnapshot(minute, nextCall, Unpicked, picked, busy, relocating, preset, meanWait, zones);
    }

    private void PolicyTick(int minute)
    {
        int candidate = pendingPreset ?? preset;
        var input = points.Select(p => new TaxiPolicyLoop.RequestPoint {
            point_id = p.Id, request_count = bucket[p],
            idle_taxis = fleet.Count(v => v.Call == null && v.RepositionDestination == null && v.Location == p),
            inbound_taxis = fleet.Count(v => v.RepositionDestination == p)
        }).ToArray();
        TaxiPolicyLoop loop = experiment;
        if (loop.IsEditorAuto)
        {
            inFlightMinute = minute;
            inFlightInput = input;
            inFlightCandidate = candidate;
            pendingPreset = null;
            inFlightPolicyTick = Task.Run(() => loop.Tick(minute, input, candidate));
            return;
        }
        TaxiPolicyLoop.ResponsePoint[] response = loop.Tick(minute, input, candidate);
        CommitPolicyTick(minute, input, candidate, response);
    }

    private DecisionTick SnapshotDecision(int minute, int candidate, TaxiPolicyLoop.RequestPoint[] input,
        TaxiPolicyLoop.ResponsePoint[] response)
    {
        var results = response.ToDictionary(p => p.point_id, StringComparer.Ordinal);
        var requests = input.ToDictionary(p => p.point_id, StringComparer.Ordinal);
        var trace = new DecisionTick { minute = minute, preset = candidate, waiting = waiting.Count,
            minimum_shortage = MinimumShortage(candidate) };
        trace.points = points.Select(p => {
            var request = requests[p.Id];
            var result = results[p.Id];
            return new DecisionPoint { point_id = p.Id, request_count = request.request_count,
                idle_taxis = request.idle_taxis, inbound_taxis = request.inbound_taxis,
                demand = result.predicted_demand_30m, multiplier = result.multiplier, gap = result.gap,
                net_shortage = result.predicted_demand_30m - result.idle_taxis - request.inbound_taxis };
        }).ToArray();
        trace.fleet = fleet.Select(v => {
            Vector3 position = v.Transform.position;
            return new DecisionFleet { taxi = v.Transform.name, location = v.Location.Id,
                active_call = v.Call == null ? "" : v.Call.Id.ToString(CultureInfo.InvariantCulture),
                reposition_destination = v.RepositionDestination == null ? "" : v.RepositionDestination.Id,
                x = position.x, y = position.y, z = position.z };
        }).ToArray();
        return trace;
    }

    private void WriteDecision(DecisionTick trace)
    {
        if (trace != null) experiment.DecisionTrace.WriteLine(JsonUtility.ToJson(trace));
    }

    private void CommitPolicyTick(int minute, TaxiPolicyLoop.RequestPoint[] input, int candidate,
        TaxiPolicyLoop.ResponsePoint[] response)
    {
        preset = candidate;
        if (inFlightPolicyTick == null || pendingPreset == candidate) pendingPreset = null;
        lastConfirmedMinute = minute;
        DecisionTick trace = experiment.DecisionTrace == null ? null : SnapshotDecision(minute, candidate, input, response);
        foreach (DemandPoint p in points) bucket[p] = 0;
        if (preset == 0 || waiting.Count != 0)
        {
            if (trace != null) trace.outcome = preset == 0 ? "off" : "waiting_queue";
            WriteDecision(trace);
            return;
        }
        double minimumShortage = MinimumShortage(preset);
        var byId = response.ToDictionary(p => p.point_id, StringComparer.Ordinal);
        var supply = input.ToDictionary(p => p.point_id, StringComparer.Ordinal);
        var destinations = response.Where(p => p.predicted_demand_30m - p.idle_taxis - supply[p.point_id].inbound_taxis >= minimumShortage)
            .OrderByDescending(p => p.multiplier)
            .ThenByDescending(p => p.predicted_demand_30m - p.idle_taxis - supply[p.point_id].inbound_taxis)
            .ThenBy(p => p.point_id, StringComparer.Ordinal);
        IEnumerable<TaxiPolicyLoop.ResponsePoint> traversal = destinations;
        if (trace != null)
        {
            var ranked = destinations.ToArray();
            var tracePoints = trace.points.ToDictionary(p => p.point_id, StringComparer.Ordinal);
            for (int i = 0; i < ranked.Length; i++) tracePoints[ranked[i].point_id].rank = i + 1;
            traversal = ranked;
        }
        int destinationRank = 0;
        foreach (var destination in traversal)
        {
            destinationRank++;
            // Stable fleet order resolves the eligible source and taxi deterministically.
            DemandPoint target = null;
            foreach (Vehicle vehicle in fleet)
            {
                DecisionAttempt attempt = null;
                if (trace != null)
                {
                    attempt = new DecisionAttempt { rank = destinationRank, taxi = vehicle.Transform.name,
                        origin = vehicle.Location.Id, destination = destination.point_id };
                    trace.attempts.Add(attempt);
                }
                if (vehicle.Call != null || vehicle.RepositionDestination != null ||
                    !(byId[vehicle.Location.Id].predicted_demand_30m < supply[vehicle.Location.Id].idle_taxis &&
                      byId[vehicle.Location.Id].multiplier < destination.multiplier))
                {
                    if (attempt != null)
                        attempt.outcome = vehicle.Call != null ? "busy" : vehicle.RepositionDestination != null ? "relocating" :
                            !(byId[vehicle.Location.Id].predicted_demand_30m < supply[vehicle.Location.Id].idle_taxis) ? "source_demand" : "multiplier";
                    continue;
                }
                target ??= points.First(p => p.Id == destination.point_id);
                LaneWaypoint[] route = CityLanes.ToStop(vehicle.Transform.position, vehicle.Location, target, vehicle.Berth, false);
                if (etaCandidates != null)
                {
                    double? limit = experiment.MaxRepositionMinutes.HasValue
                        ? Math.Min(experiment.MaxRepositionMinutes.Value, (double)EndMinute - minute) : (double?)null;
                    double eta = EstimateEta(vehicle.Transform, route, out double units);
                    bool valid = !double.IsNaN(eta) && !double.IsInfinity(eta);
                    bool reject = limit.HasValue && (!valid || eta > limit.Value);
                    string decision = reject ? (valid ? "over_limit" : "invalid_eta") : "started";
                    if (!reject && experiment.RemainingDemandFilter)
                    {
                        var destSupply = supply[destination.point_id];
                        reject = !SumRemaining(destination.predicted_calls_5m, eta, destSupply.idle_taxis,
                            destSupply.inbound_taxis, minimumShortage, out int included, out double remaining, out double residual);
                        if (reject) decision = "insufficient_remaining_demand";
                        remainingCandidates.WriteLine(FormattableString.Invariant($"{minute},{vehicle.Transform.name},{vehicle.Location.Id},{target.Id},{eta:R},{included},{remaining:R},{destSupply.idle_taxis},{destSupply.inbound_taxis},{residual:R},{minimumShortage:R},{decision}"));
                    }
                    etaCandidates.WriteLine(FormattableString.Invariant($"{minute},{vehicle.Transform.name},{vehicle.Location.Id},{target.Id},{units:R},{eta:R},{limit:R},{decision}"));
                    if (attempt != null)
                    {
                        attempt.eta = eta.ToString("R", CultureInfo.InvariantCulture);
                        attempt.limit = limit.HasValue ? limit.Value.ToString("R", CultureInfo.InvariantCulture) : "";
                        attempt.route_units = units.ToString("R", CultureInfo.InvariantCulture);
                        attempt.outcome = decision;
                    }
                    if (reject) continue;
                    vehicle.RouteUnits = units; vehicle.EtaMinutes = eta;
                    vehicle.PhysicalSeconds = 0; vehicle.DriveClockMinutes = 0;
                    Array.Clear(vehicle.CauseFrames, 0, vehicle.CauseFrames.Length);
                }
                if (trace != null)
                {
                    attempt.outcome = "started";
                    trace.outcome = "started";
                    trace.started_taxi = vehicle.Transform.name;
                    trace.started_origin = vehicle.Location.Id;
                    trace.started_destination = target.Id;
                }
                vehicle.RepositionOrigin = vehicle.Location; vehicle.RepositionDestination = target;
                vehicle.RepositionDecision = minute; vehicle.CurrentRepositionUnits = 0;
                vehicle.Drive.Begin(route);
                roadUsers.Add(vehicle.Transform); focus = vehicle;
                RecordReposition("started", vehicle);
                WriteDecision(trace);
                return;
            }
        }
        WriteDecision(trace);
    }

    private void RecordReposition(string stage, Vehicle vehicle)
    {
        experiment.Reposition.WriteLine(FormattableString.Invariant(
            $"{stage},{vehicle.RepositionDecision},{clock:F3},{vehicle.Transform.name},{vehicle.RepositionOrigin.Id},{vehicle.RepositionDestination.Id}"));
        if (stage == "started") effectsStarted[vehicle.RepositionDestination]++;
        else if (stage == "arrived") effectsArrived[vehicle.RepositionDestination]++;
    }

    private static float TaxiBerth(int index, int count) => (index - (count - 1) * .5f) * 10f;

    private double EstimateEta(Transform start, LaneWaypoint[] route, out double units)
    {
        double rate = MinutesPerSecond;
        int frames = Frames(start.position, start.rotation, route, rate, out units);
        // Multiply first, then divide by the canonical capture rate. Do not widen 1/30f.
        return frames > 0 ? frames * rate / CaptureFramesPerSecond : double.NaN;
    }

    private int Frames(Vector3 start, Quaternion rotation, LaneWaypoint[] route, double rate, out double units)
    {
        units = 0;
        Vector3 position = start;
        foreach (LaneWaypoint waypoint in route)
        {
            units += Vector3.Distance(position, waypoint.Position);
            position = waypoint.Position;
        }
        if (route.Length == 0 || double.IsNaN(units) || double.IsInfinity(units) ||
            !(vehicleSpeed > 0) || float.IsInfinity(vehicleSpeed) ||
            !(rate > 0) || double.IsInfinity(rate)) return -1;
        foreach (LaneWaypoint waypoint in route)
            if (!(waypoint.SpeedLimit > 0)) return -1;

        if (etaShadow == null)
        {
            var shadow = new GameObject("Taxi ETA shadow") { hideFlags = HideFlags.HideAndDontSave };
            shadow.SetActive(false);
            etaShadow = shadow.transform;
        }
        etaShadow.SetPositionAndRotation(start, rotation);
        shadowDrive.Begin(route);
        var shadowJunctions = new JunctionTraffic();
        for (int frames = 1; frames <= MaxShadowFrames; frames++)
        {
            bool arrived = shadowDrive.Advance(etaShadow, vehicleSpeed, Array.Empty<Transform>(), shadowJunctions, CaptureStep, out _);
            if (float.IsNaN(shadowDrive.Speed) || float.IsInfinity(shadowDrive.Speed)) return -1;
            if (arrived) return frames;
        }
        return -1;
    }

    private static bool SumRemaining(double[] buckets, double eta, int idle, int inbound, double threshold,
        out int included, out double remaining, out double residual)
    {
        included = 0;
        remaining = 0;
        for (int i = 0; i < buckets.Length; i++)
            if (eta <= 5 * i)
            {
                included++;
                remaining += buckets[i];
            }
        residual = remaining - idle - inbound;
        return residual >= threshold;
    }

#if UNITY_EDITOR
    // Observation only: the location is the last reached demand point, not a
    // claim that a moving taxi is currently at that point. A pending async
    // policy response must be committed before a boundary can be observed.
    public bool TryFrameObservation(int requestedMinute, out double actualMinute, out string[] ids, out string[] rows)
    {
        actualMinute = experiment?.MinutesPerSecond != null ? preciseClock : clock;
        ids = null; rows = null;
        if (!simulationReady || fleet == null || inFlightPolicyTick != null) return false;
        if (actualMinute != requestedMinute) return false;
        var names = new HashSet<string>(StringComparer.Ordinal);
        ids = new string[fleet.Length];
        rows = new string[fleet.Length];
        for (int i = 0; i < fleet.Length; i++)
        {
            Vehicle v = fleet[i];
            if (v.Transform == null || v.Location == null || string.IsNullOrEmpty(v.Transform.name) || !names.Add(v.Transform.name))
                throw new InvalidOperationException("Frame observation requires unique taxi IDs and locations.");
            Vector3 p = v.Transform.position;
            if (float.IsNaN(p.x) || float.IsInfinity(p.x) || float.IsNaN(p.y) || float.IsInfinity(p.y) || float.IsNaN(p.z) || float.IsInfinity(p.z))
                throw new InvalidOperationException("Frame observation has a non-finite position.");
            string state = v.Call == null ? (v.RepositionDestination == null ? "idle" : "repositioning") :
                v.Carrying ? "carrying" : v.BoardingTime > 0 ? "boarding" : "pickup";
            ids[i] = v.Transform.name;
            rows[i] = FormattableString.Invariant($"{requestedMinute},{actualMinute:R},{FrameCsv(ids[i])},{p.x:R},{p.y:R},{p.z:R},{state},{FrameCsv(v.Location.Id)}");
        }
        if (rows.Length != 3) throw new InvalidOperationException("Frame observation requires three taxis.");
        return true;
    }

    private static string FrameCsv(string value) => "\"" + value.Replace("\"", "\"\"") + "\"";

    public static bool TestSumRemaining(double[] buckets, double eta, int idle, int inbound,
        out int included, out double remaining, out double residual) =>
        SumRemaining(buckets, eta, idle, inbound, .08, out included, out remaining, out residual);

    public void WriteRouteProbe(string path)
    {
        if (Application.isPlaying) throw new InvalidOperationException("Route probe requires Edit Mode.");
        var probePoints = CityDemand.ReadPoints(cityPoints).OrderBy(p => p.Id, StringComparer.Ordinal).ToArray();
        string[] expected = { "A1", "A2", "A3", "B1", "B2", "B3", "C1", "C2", "C3" };
        if (!probePoints.Select(p => p.Id).SequenceEqual(expected) || taxis == null || taxis.Length != 3 || taxis.Any(t => t == null))
            throw new InvalidOperationException("Route probe requires the nine city points and three scene taxis.");
        var rows = new List<string>(217) { "origin,destination,berth,frames,unity_seconds,route_units" };
        try
        {
            Quaternion facing = Quaternion.LookRotation(Vector3.left);
            foreach (DemandPoint from in probePoints)
                foreach (DemandPoint to in probePoints)
                {
                    if (from == to) continue;
                    for (int i = 0; i < taxis.Length; i++)
                    {
                        float berth = TaxiBerth(i, taxis.Length);
                        Vector3 start = CityLanes.CurbStop(from, berth, false);
                        LaneWaypoint[] route = CityLanes.ToStop(start, from, to, berth, true);
                        int frames = Frames(start, facing, route, 1d, out double units);
                        if (frames <= 0) throw new InvalidOperationException($"Invalid probe frames for {from.Id} to {to.Id}, berth index {i}.");
                        rows.Add(FormattableString.Invariant($"{from.Id},{to.Id},{berth:R},{frames},{(double)frames / CaptureFramesPerSecond:R},{units:R}"));
                    }
                }
        }
        finally { CleanEtaShadow(); }
        using var file = new FileStream(path, FileMode.CreateNew, FileAccess.Write);
        using var writer = new StreamWriter(file, new System.Text.UTF8Encoding(false)) { NewLine = "\n" };
        foreach (string row in rows) writer.WriteLine(row);
    }
#endif

    private void CleanEtaShadow()
    {
        if (etaShadow == null) return;
        if (Application.isPlaying) Destroy(etaShadow.gameObject);
        else DestroyImmediate(etaShadow.gameObject);
        etaShadow = null;
    }

    private void RecordEtaTrip(string outcome, Vehicle v)
    {
        etaTrips?.WriteLine(FormattableString.Invariant($"{v.RepositionDecision},{clock:F3},{v.Transform.name},{v.RepositionOrigin.Id},{v.RepositionDestination.Id},{v.RouteUnits:R},{v.EtaMinutes:R},{outcome},{v.CauseFrames[0]},{v.CauseFrames[1]},{v.CauseFrames[2]},{v.CauseFrames[3]},{v.CauseFrames[4]},{v.PhysicalSeconds:R},{v.PhysicalSeconds * MinutesPerSecond:R},{v.DriveClockMinutes:R}"));
    }

    private void WriteSummary()
    {
        if (etaTrips != null)
            foreach (Vehicle vehicle in fleet)
                if (vehicle.RepositionDestination != null) RecordEtaTrip("cutoff", vehicle);
        using (var file = new StreamWriter(Path.Combine(experiment.DirectoryPath, "fleet.csv")))
        {
            file.WriteLine("taxi,pickup_units,reposition_units");
            foreach (Vehicle v in fleet) file.WriteLine(FormattableString.Invariant($"{v.Transform.name},{v.PickupUnits:F6},{v.RepositionUnits:F6}"));
        }
        using (var file = new StreamWriter(Path.Combine(experiment.DirectoryPath, "run.csv")))
        {
            file.WriteLine("mode,seed,sample_fraction,start_minute,end_minute,scheduled_calls,spawned_calls,completed_trips,sim_date,session_id,observations_sha256");
            file.WriteLine(FormattableString.Invariant($"{experiment.Mode},{runSeed},{sampleFraction:R},420,1350,{schedule.Count},{nextCall},{CompletedTrips},{experiment.SimDate:yyyy-MM-dd},{experiment.SessionId},{experiment.ObservationsSha256}"));
        }
        log.Flush(); experiment.Close();
        etaCandidates?.Dispose(); etaCandidates = null;
        etaTrips?.Dispose(); etaTrips = null;
        remainingCandidates?.Dispose(); remainingCandidates = null;
        effectsWriter?.Dispose(); effectsWriter = null;
    }

    private void Spawn(DemandCall call)
    {
        var group = new GameObject($"Call {call.Id:000} · {call.Origin.Id} → {call.Destination.Id}");
        group.transform.SetParent(transform); group.transform.position = call.Origin.WaitingArea;
        for (int i = 0; i < call.Passengers; i++)
        {
            GameObject passenger = Instantiate(passengerTemplate, group.transform);
            passenger.transform.localPosition = new Vector3((i % 3 - 1) * .58f, 0, (i / 3) * .65f);
            passenger.SetActive(true);
        }
        call.WaitingGroup = group; waiting.Enqueue(call); waitingByPoint[call.Origin]++; bucket[call.Origin]++;
        unpickedRequestMinutes += call.Minute;
        Record("requested", call);
    }

    private Vehicle NearestIdleTaxi(DemandPoint origin, out LaneWaypoint[] bestRoute)
    {
        Vehicle nearest = null; float best = float.PositiveInfinity; bestRoute = null;
        foreach (Vehicle vehicle in fleet)
        {
            if (vehicle.Call != null || vehicle.RepositionDestination != null) continue;
            Vector3 position = vehicle.Transform.position;
            LaneWaypoint[] route = CityLanes.ToStop(position, vehicle.Location, origin, vehicle.Berth, false);
            float distance = 0;
            foreach (LaneWaypoint waypoint in route) { distance += Vector3.Distance(position, waypoint.Position); position = waypoint.Position; }
            if (distance < best) { nearest = vehicle; best = distance; bestRoute = route; }
        }
        return nearest;
    }

    private void SetUpTraffic()
    {
        foreach (GameObject root in gameObject.scene.GetRootGameObjects())
        {
            if (root.name == "Obstacles") foreach (Transform obstacle in root.transform) obstacle.localScale *= TrafficScale;
            if (root.name != "Traffic") continue;
            var traffic = root.GetComponentsInChildren<TrafficLoop>().OrderBy(car => car.name, StringComparer.Ordinal).ToArray();
            var circuits = new[] { CityLanes.TrafficCircuit(0, 0), CityLanes.TrafficCircuit(2, 0), CityLanes.TrafficCircuit(0, 2), CityLanes.TrafficCircuit(2, 2), CityLanes.TrafficCircuit(1, 1) };
            for (int i = 0; i < traffic.Length; i++)
            {
                Transform car = traffic[i].transform; car.localScale *= TrafficScale; roadUsers.Add(car);
                int circuit = i % circuits.Length; int count = (traffic.Length + circuits.Length - 1 - circuit) / circuits.Length;
                traffic[i].FollowLanes(circuits[circuit], (i / circuits.Length + .25f) / count, roadUsers, junctions);
            }
        }
    }

    private void Advance(Vehicle vehicle, double clockDelta)
    {
        DemandCall call = vehicle.Call;
        if (call == null && vehicle.RepositionDestination == null) return;
        if (call != null && vehicle.BoardingTime > 0f)
        {
            vehicle.BoardingTime -= Time.deltaTime;
            if (vehicle.BoardingTime > 0f) return;
            Destroy(call.WaitingGroup); waitingByPoint[call.Origin]--; vehicle.Location = call.Origin; vehicle.Carrying = true;
            picked++; unpickedRequestMinutes -= call.Minute; pickedWaitMinutes += (double)clock - call.Minute;
            vehicle.Drive.Begin(CityLanes.ToStop(vehicle.Transform.position, call.Origin, call.Destination, vehicle.Berth, true));
            roadUsers.Add(vehicle.Transform); Record("picked_up", call, vehicle.Transform.name); return;
        }
        Vector3 before = vehicle.Transform.position;
        bool arrived;
        if (call == null && etaTrips != null)
        {
            float deltaTime = Time.deltaTime;
            arrived = vehicle.Drive.Advance(vehicle.Transform, vehicleSpeed, roadUsers, junctions, deltaTime, out LaneDrive.FrameCause cause);
            vehicle.CauseFrames[(int)cause]++;
            vehicle.PhysicalSeconds += deltaTime;
            vehicle.DriveClockMinutes += clockDelta;
        }
        else arrived = vehicle.Drive.Advance(vehicle.Transform, vehicleSpeed, roadUsers, junctions);
        float moved = Vector3.Distance(before, vehicle.Transform.position);
        if (call == null) { vehicle.RepositionUnits += moved; vehicle.CurrentRepositionUnits += moved; }
        else if (!vehicle.Carrying) vehicle.PickupUnits += moved;
        if (!arrived) return;
        roadUsers.Remove(vehicle.Transform);
        if (call == null)
        {
            RecordEtaTrip("arrived", vehicle);
            RecordReposition("arrived", vehicle); vehicle.Location = vehicle.RepositionDestination;
            vehicle.RepositionDestination = null; vehicle.RepositionOrigin = null; return;
        }
        if (!vehicle.Carrying) { vehicle.BoardingTime = BoardingSeconds; return; }
        vehicle.Location = call.Destination; vehicle.Call = null; vehicle.Carrying = false;
        CompletedTrips++; Record("dropped_off", call, vehicle.Transform.name);
    }

    private void Record(string stage, DemandCall call, string taxi = "") => log.WriteLine(FormattableString.Invariant(
        $"{stage},{call.Id},{call.Minute:F3},{clock:F3},{call.Origin.Id},{call.Destination.Id},{call.Passengers},{taxi},{dayType},{runSeed}"));

    private void LateUpdate()
    {
        if (cityCamera == null) return;
        if (overview || focus == null)
        {
            cityCamera.transform.SetPositionAndRotation(new Vector3(0, 300, 0), Quaternion.Euler(90, 0, 0));
            cityCamera.orthographicSize = Mathf.Max(213f, 235f / cityCamera.aspect);
        }
        else
        {
            Vector3 offset = new Vector3(4, 38, -7);
            cityCamera.transform.SetPositionAndRotation(focus.Transform.position + offset, Quaternion.LookRotation(-offset));
            cityCamera.orthographicSize = 24f;
        }
    }

    private string StartupStatus
    {
        get
        {
#if UNITY_EDITOR
            return serviceHost?.StatusText;
#else
            return null;
#endif
        }
    }

    private void DrawAssignmentEffects()
    {
        if (!Application.isBatchMode && showAssignmentEffects && dashboard != null)
        {
            effectsPanel ??= new TaxiAssignmentEffectsPanel();
            effectsPanel.Draw(latestEffects, ExperimentFailure != null);
        }
    }

    private void OnGUI()
    {
        if (!simulationReady || schedule == null || fleet == null)
        {
            DrawAssignmentEffects(); dashboard?.DrawStartup(failureDetail ?? StartupStatus ?? "Starting taxi policy service…",
                ExperimentFailure != null);
            return;
        }
        if (hudStyle == null)
        {
            hudStyle = new GUIStyle(GUI.skin.label) { fontSize = 14 }; hudStyle.normal.textColor = Color.white;
            pointStyle = new GUIStyle(GUI.skin.box) { alignment = TextAnchor.MiddleCenter, fontSize = 15 }; pointStyle.normal.textColor = Color.white;
            taxiTagStyle = new GUIStyle(GUI.skin.label) { alignment = TextAnchor.MiddleCenter, fontSize = 13, fontStyle = FontStyle.Bold }; taxiTagStyle.normal.textColor = Color.white;
        }
        if (overview)
        {
            foreach (DemandPoint point in points)
            {
                Vector3 screen = cityCamera.WorldToScreenPoint(point.WaitingArea + Vector3.up * 4); int count = waitingByPoint[point];
                GUI.backgroundColor = count > 0 ? new Color(1f, .67f, .22f) : new Color(.26f, .63f, .85f);
                GUI.Box(new Rect(screen.x - 26, Screen.height - screen.y - 12, 52, 25), $"{point.Id}  {count}", pointStyle);
            }
            GUI.backgroundColor = Color.white;
        }
        taxiTags.Clear(); foreach (Vehicle vehicle in fleet) DrawTaxiTag(vehicle);
        GUI.color = new Color(.08f, .12f, .18f, .98f); GUI.DrawTexture(new Rect(16, 16, 304, 113), Texture2D.whiteTexture); GUI.color = Color.white;
        int minute = Mathf.FloorToInt(clock); string status = finished ? "Complete" : $"{minute / 60:00}:{minute % 60:00}";
        GUI.Label(new Rect(29, 24, 274, 24), $"{status}  |  {dayType}  |  Seed {runSeed}", hudStyle);
        GUI.Label(new Rect(29, 51, 274, 24), $"Calls {nextCall}/{schedule.Count}   Queue {waiting.Count}   Served {CompletedTrips}", hudStyle);
        DemandCall trip = focus?.Call;
        if (trip != null) GUI.Label(new Rect(151, 85, 170, 27), $"{trip.Origin.Id} → {trip.Destination.Id}  |  {trip.Passengers} pax", hudStyle);
        if (GUI.Button(new Rect(29, 85, 107, 27), overview ? "Follow taxi" : "City overview")) overview = !overview;
        if (dashboard != null)
            dashboard.Draw(clock, Unpicked, picked, MeanWaitMinutes, EmptyUnits, preset, pendingPreset,
                experiment.Interactive && NextPolicyMinute != 0, finished, ExperimentFailure != null, SelectPreset,
                NextPolicyMinute, experiment, lastConfirmedMinute,
                inFlightPolicyTick == null ? (int?)null : inFlightCandidate, failureDetail);
        DrawAssignmentEffects();
    }

    private void DrawTaxiTag(Vehicle vehicle)
    {
        DemandCall call = vehicle.Call;
        if (call == null && vehicle.RepositionDestination == null) return;
        Vector3 screen = cityCamera.WorldToScreenPoint(vehicle.Transform.position + Vector3.up * 3.2f);
        if (screen.z <= 0 || screen.x < 0 || screen.x > Screen.width || screen.y < 0 || screen.y > Screen.height) return;
        float y = Screen.height - screen.y; float scale = Mathf.Clamp(Screen.height / 720f, 1f, 2.5f);
        taxiTagStyle.fontSize = Mathf.RoundToInt(14f * scale);
        Rect box = new Rect(screen.x - 80 * scale, y - 39 * scale, 160 * scale, 25 * scale);
        for (int i = 0; i < taxiTags.Count; i++) { if (!box.Overlaps(taxiTags[i])) continue; box.y = taxiTags[i].yMin - box.height - 3 * scale; i = -1; }
        taxiTags.Add(box); GUI.color = vehicle.Carrying ? new Color(.04f, .31f, .36f, .95f) : new Color(.51f, .27f, .04f, .95f);
        GUI.DrawTexture(new Rect(screen.x - scale, box.yMax, 2 * scale, y - box.yMax), Texture2D.whiteTexture); GUI.DrawTexture(box, Texture2D.whiteTexture); GUI.color = Color.white;
        string label = call == null ? $"Reposition {vehicle.RepositionDestination.Id}" : vehicle.Carrying ? $"Drop-off {call.Destination.Id}" : $"Pickup {call.Origin.Id}";
        GUI.Label(box, $"{vehicle.Transform.name}  ·  {label}", taxiTagStyle);
    }
    private void OnDestroy()
    {
        if (inFlightPolicyTick != null)
            _ = inFlightPolicyTick.ContinueWith(task => { _ = task.Exception; },
                System.Threading.CancellationToken.None, TaskContinuationOptions.OnlyOnFaulted, TaskScheduler.Default);
        try { DisposeServiceHost(); }
        catch (Exception cleanupFailure) { Debug.LogException(cleanupFailure); }
        log?.Dispose(); experiment?.Close();
        etaCandidates?.Dispose(); etaTrips?.Dispose(); remainingCandidates?.Dispose();
        effectsWriter?.Dispose();
        CleanEtaShadow();
        if (experiment != null) Time.captureDeltaTime = 0;
    }
}
