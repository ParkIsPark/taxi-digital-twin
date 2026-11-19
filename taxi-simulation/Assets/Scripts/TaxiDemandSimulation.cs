using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using UnityEngine;

public sealed class TaxiDemandSimulation : MonoBehaviour
{
    private const float LastRequestMinute = 22f * 60f;
    private const float TaxiScale = 1.3f;
    private const float TrafficScale = 1.2f;
    private const float BoardingSeconds = 1.1f;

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

    private readonly Queue<DemandCall> waiting = new();
    private readonly Dictionary<DemandPoint, int> waitingByPoint = new();
    private readonly List<Transform> roadUsers = new();
    private readonly JunctionTraffic junctions = new();
    private readonly List<Rect> taxiTags = new();
    private DemandPoint[] points;
    private List<DemandCall> schedule;
    private Vehicle[] fleet;
    private Vehicle focus;
    private StreamWriter log;
    private GUIStyle pointStyle;
    private GUIStyle hudStyle;
    private GUIStyle taxiTagStyle;
    private float clock = 7f * 60f;
    private int nextCall;
    private int runSeed;
    private string dayType;
    private bool overview = true;
    private bool finished;

    public int SpawnedCalls => nextCall;
    public int CompletedTrips { get; private set; }
    public string EventLogPath { get; private set; }

    private void Start()
    {
        points = CityDemand.ReadPoints(cityPoints);
        dayType = weekend ? "weekend" : "weekday";
        runSeed = seed;
        schedule = CityDemand.Schedule(points, pointDistributions, dayType,
            runSeed, sampleFraction, clock, LastRequestMinute);
        foreach (DemandPoint point in points)
            waitingByPoint.Add(point, 0);

        fleet = new Vehicle[taxis.Length];
        for (int i = 0; i < fleet.Length; i++)
        {
            DemandPoint stand = points[i * (points.Length - 1) / Mathf.Max(1, fleet.Length - 1)];
            float berth = (i - (fleet.Length - 1) * .5f) * 10f;
            taxis[i].localScale *= TaxiScale;
            taxis[i].SetPositionAndRotation(CityLanes.CurbStop(stand, berth, false), Quaternion.LookRotation(Vector3.left));
            fleet[i] = new Vehicle
            {
                Transform = taxis[i], Location = stand, Berth = berth,
                Animations = taxis[i].GetComponentsInChildren<Animator>()
            };
        }
        SetUpTraffic();

        EventLogPath = Path.Combine(Application.persistentDataPath, $"taxi-events-{Guid.NewGuid():N}.csv");
        Directory.CreateDirectory(Application.persistentDataPath);
        log = new StreamWriter(EventLogPath) { AutoFlush = true };
        log.WriteLine("event,call_id,request_minute,event_minute,origin,destination,passengers,taxi,day_type,seed");
        Debug.Log($"Taxi demand scheduled {schedule.Count} calls. Event CSV: {EventLogPath}");
    }

    private void Update()
    {
        if (schedule == null || finished)
            return;

        clock += Time.deltaTime * simulationMinutesPerSecond;
        while (nextCall < schedule.Count && schedule[nextCall].Minute <= clock)
            Spawn(schedule[nextCall++]);

        foreach (Vehicle vehicle in fleet)
        {
            Advance(vehicle);
            foreach (Animator animation in vehicle.Animations)
                animation.speed = vehicle.Drive.Speed / 7f;
        }

        while (waiting.TryPeek(out DemandCall call))
        {
            Vehicle vehicle = NearestIdleTaxi(call.Origin, out LaneWaypoint[] route);
            if (vehicle == null)
                break;

            waiting.Dequeue();
            vehicle.Call = call;
            vehicle.Drive.Begin(route);
            roadUsers.Add(vehicle.Transform);
            focus = vehicle;
            Record("assigned", call, vehicle.Transform.name);
        }

        finished = clock >= LastRequestMinute && CompletedTrips == schedule.Count;
    }

    private void Spawn(DemandCall call)
    {
        var group = new GameObject($"Call {call.Id:000} · {call.Origin.Id} → {call.Destination.Id}");
        group.transform.SetParent(transform);
        group.transform.position = call.Origin.WaitingArea;
        for (int i = 0; i < call.Passengers; i++)
        {
            GameObject passenger = Instantiate(passengerTemplate, group.transform);
            passenger.transform.localPosition = new Vector3((i % 3 - 1) * .58f, 0, (i / 3) * .65f);
            passenger.SetActive(true);
        }
        call.WaitingGroup = group;
        waiting.Enqueue(call);
        waitingByPoint[call.Origin]++;
        Record("requested", call);
    }

    private Vehicle NearestIdleTaxi(DemandPoint origin, out LaneWaypoint[] bestRoute)
    {
        Vehicle nearest = null;
        float best = float.PositiveInfinity;
        bestRoute = null;
        foreach (Vehicle vehicle in fleet)
        {
            if (vehicle.Call != null)
                continue;

            Vector3 position = vehicle.Transform.position;
            LaneWaypoint[] route = CityLanes.ToStop(position, vehicle.Location, origin, vehicle.Berth, false);
            float distance = 0;
            foreach (LaneWaypoint waypoint in route)
            {
                distance += Vector3.Distance(position, waypoint.Position);
                position = waypoint.Position;
            }
            if (distance < best)
            {
                nearest = vehicle;
                best = distance;
                bestRoute = route;
            }
        }
        return nearest;
    }

    private void SetUpTraffic()
    {
        foreach (GameObject root in gameObject.scene.GetRootGameObjects())
        {
            if (root.name == "Obstacles")
                foreach (Transform obstacle in root.transform)
                    obstacle.localScale *= TrafficScale;

            if (root.name != "Traffic")
                continue;

            var traffic = root.GetComponentsInChildren<TrafficLoop>().OrderBy(car => car.name, StringComparer.Ordinal).ToArray();
            var circuits = new[]
            {
                CityLanes.TrafficCircuit(0, 0), CityLanes.TrafficCircuit(2, 0),
                CityLanes.TrafficCircuit(0, 2), CityLanes.TrafficCircuit(2, 2),
                CityLanes.TrafficCircuit(1, 1)
            };
            for (int i = 0; i < traffic.Length; i++)
            {
                Transform car = traffic[i].transform;
                car.localScale *= TrafficScale;
                roadUsers.Add(car);
                int circuit = i % circuits.Length;
                int count = (traffic.Length + circuits.Length - 1 - circuit) / circuits.Length;
                traffic[i].FollowLanes(circuits[circuit], (i / circuits.Length + .25f) / count, roadUsers, junctions);
            }
        }
    }

    private void Advance(Vehicle vehicle)
    {
        DemandCall call = vehicle.Call;
        if (call == null)
            return;

        if (vehicle.BoardingTime > 0f)
        {
            vehicle.BoardingTime -= Time.deltaTime;
            if (vehicle.BoardingTime > 0f)
                return;

            Destroy(call.WaitingGroup);
            waitingByPoint[call.Origin]--;
            vehicle.Location = call.Origin;
            vehicle.Carrying = true;
            vehicle.Drive.Begin(CityLanes.ToStop(vehicle.Transform.position, call.Origin, call.Destination, vehicle.Berth, true));
            roadUsers.Add(vehicle.Transform);
            Record("picked_up", call, vehicle.Transform.name);
            return;
        }

        if (!vehicle.Drive.Advance(vehicle.Transform, vehicleSpeed, roadUsers, junctions))
            return;

        roadUsers.Remove(vehicle.Transform);
        if (!vehicle.Carrying)
        {
            vehicle.BoardingTime = BoardingSeconds;
            return;
        }

        vehicle.Location = call.Destination;
        vehicle.Call = null;
        vehicle.Carrying = false;
        CompletedTrips++;
        Record("dropped_off", call, vehicle.Transform.name);
    }

    private void Record(string stage, DemandCall call, string taxi = "")
    {
        log.WriteLine(FormattableString.Invariant(
            $"{stage},{call.Id},{call.Minute:F3},{clock:F3},{call.Origin.Id},{call.Destination.Id},{call.Passengers},{taxi},{dayType},{runSeed}"));
    }

    private void LateUpdate()
    {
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

    private void OnGUI()
    {
        if (schedule == null)
            return;

        if (hudStyle == null)
        {
            hudStyle = new GUIStyle(GUI.skin.label) { fontSize = 14 };
            hudStyle.normal.textColor = Color.white;
            pointStyle = new GUIStyle(GUI.skin.box) { alignment = TextAnchor.MiddleCenter, fontSize = 15 };
            pointStyle.normal.textColor = Color.white;
            taxiTagStyle = new GUIStyle(GUI.skin.label)
            {
                alignment = TextAnchor.MiddleCenter, fontSize = 13, fontStyle = FontStyle.Bold
            };
            taxiTagStyle.normal.textColor = Color.white;
        }

        if (overview)
        {
            foreach (DemandPoint point in points)
            {
                Vector3 screen = cityCamera.WorldToScreenPoint(point.WaitingArea + Vector3.up * 4);
                int count = waitingByPoint[point];
                GUI.backgroundColor = count > 0 ? new Color(1f, .67f, .22f) : new Color(.26f, .63f, .85f);
                GUI.Box(new Rect(screen.x - 26, Screen.height - screen.y - 12, 52, 25), $"{point.Id}  {count}", pointStyle);
            }
            GUI.backgroundColor = Color.white;
        }

        taxiTags.Clear();
        foreach (Vehicle vehicle in fleet)
            DrawTaxiTag(vehicle);

        GUI.color = new Color(.08f, .12f, .18f, .98f);
        GUI.DrawTexture(new Rect(16, 16, 304, 113), Texture2D.whiteTexture);
        GUI.color = Color.white;
        int minute = Mathf.FloorToInt(clock);
        string status = finished ? "Complete" : $"{minute / 60:00}:{minute % 60:00}";
        GUI.Label(new Rect(29, 24, 274, 24), $"{status}  |  {dayType}  |  Seed {runSeed}", hudStyle);
        GUI.Label(new Rect(29, 51, 274, 24), $"Calls {nextCall}/{schedule.Count}   Queue {waiting.Count}   Served {CompletedTrips}", hudStyle);
        DemandCall trip = focus?.Call;
        if (trip != null)
            GUI.Label(new Rect(151, 85, 170, 27), $"{trip.Origin.Id} → {trip.Destination.Id}  |  {trip.Passengers} pax", hudStyle);
        if (GUI.Button(new Rect(29, 85, 107, 27), overview ? "Follow taxi" : "City overview"))
            overview = !overview;
    }

    private void DrawTaxiTag(Vehicle vehicle)
    {
        DemandCall call = vehicle.Call;
        if (call == null)
            return;

        Vector3 screen = cityCamera.WorldToScreenPoint(vehicle.Transform.position + Vector3.up * 3.2f);
        if (screen.z <= 0 || screen.x < 0 || screen.x > Screen.width || screen.y < 0 || screen.y > Screen.height)
            return;

        float y = Screen.height - screen.y;
        float scale = Mathf.Clamp(Screen.height / 720f, 1f, 2.5f);
        taxiTagStyle.fontSize = Mathf.RoundToInt(14f * scale);
        Rect box = new Rect(screen.x - 80 * scale, y - 39 * scale, 160 * scale, 25 * scale);
        for (int i = 0; i < taxiTags.Count; i++)
        {
            if (!box.Overlaps(taxiTags[i]))
                continue;

            box.y = taxiTags[i].yMin - box.height - 3 * scale;
            i = -1;
        }
        taxiTags.Add(box);
        GUI.color = vehicle.Carrying ? new Color(.04f, .31f, .36f, .95f) : new Color(.51f, .27f, .04f, .95f);
        GUI.DrawTexture(new Rect(screen.x - scale, box.yMax, 2 * scale, y - box.yMax), Texture2D.whiteTexture);
        GUI.DrawTexture(box, Texture2D.whiteTexture);
        GUI.color = Color.white;
        string label = vehicle.Carrying ? $"Drop-off {call.Destination.Id}" : $"Pickup {call.Origin.Id}";
        GUI.Label(box, $"{vehicle.Transform.name}  ·  {label}", taxiTagStyle);
    }

    private void OnDestroy() => log?.Dispose();
}
