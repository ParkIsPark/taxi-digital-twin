using UnityEngine;

public sealed class TaxiTrip : MonoBehaviour
{
    private enum Phase
    {
        WaitingForCall,
        DrivingToPickup,
        Boarding,
        DrivingToDropoff,
        Complete
    }

    [SerializeField] private Transform[] route;
    [SerializeField] private int pickupIndex;
    [SerializeField] private GameObject passenger;
    [SerializeField] private GameObject pickupMarker;
    [SerializeField] private Transform dropoff;
    [SerializeField, Min(0.1f)] private float speed = 8f;

    private Phase phase;
    private float phaseTime;
    private int nextWaypoint;
    private Vector3 passengerStart;
    private GUIStyle heading;
    private GUIStyle label;

    private void Start()
    {
        if (route == null || pickupIndex < 1 || pickupIndex >= route.Length - 1 ||
            System.Array.Exists(route, waypoint => waypoint == null) || passenger == null ||
            pickupMarker == null || dropoff == null)
        {
            Debug.LogError("A taxi trip needs a start, an interior pickup, a final waypoint and passenger references.", this);
            enabled = false;
            return;
        }
        passengerStart = passenger.transform.position;
        BeginTrip();
    }

    private void Update()
    {
        phaseTime += Time.deltaTime;
        switch (phase)
        {
            case Phase.WaitingForCall:
                if (phaseTime >= 1.2f)
                {
                    pickupMarker.SetActive(true);
                    ChangePhase(Phase.DrivingToPickup);
                }
                break;
            case Phase.DrivingToPickup:
            case Phase.DrivingToDropoff:
                AdvanceTaxi();
                break;
            case Phase.Boarding:
                if (phaseTime >= 0.8f)
                {
                    passenger.SetActive(false);
                    pickupMarker.SetActive(false);
                    ChangePhase(Phase.DrivingToDropoff);
                }
                break;
        }
    }

    private void BeginTrip()
    {
        transform.position = route[0].position;
        transform.rotation = Quaternion.LookRotation(route[1].position - route[0].position);
        nextWaypoint = 1;
        passenger.transform.position = passengerStart;
        passenger.SetActive(true);
        pickupMarker.SetActive(false);
        ChangePhase(Phase.WaitingForCall);
    }

    private void AdvanceTaxi()
    {
        Vector3 target = route[nextWaypoint].position;
        RoadMotion.Move(transform, target, speed);
        if (transform.position != target)
            return;

        int reachedWaypoint = nextWaypoint++;
        if (reachedWaypoint == pickupIndex)
        {
            ChangePhase(Phase.Boarding);
        }
        else if (nextWaypoint == route.Length)
        {
            passenger.transform.position = dropoff.position;
            passenger.SetActive(true);
            ChangePhase(Phase.Complete);
        }
    }

    private void ChangePhase(Phase nextPhase)
    {
        phase = nextPhase;
        phaseTime = 0f;
    }

    private void OnGUI()
    {
        if (heading == null)
        {
            heading = new GUIStyle(GUI.skin.label) { fontSize = 17, fontStyle = FontStyle.Bold };
            label = new GUIStyle(GUI.skin.label) { fontSize = 14 };
            heading.normal.textColor = Color.white;
            label.normal.textColor = Color.white;
        }

        GUI.color = new Color(0.09f, 0.13f, 0.18f, 0.95f);
        GUI.DrawTexture(new Rect(18, 18, 240, phase == Phase.Complete ? 115 : 79), Texture2D.whiteTexture);
        GUI.color = Color.white;
        GUI.Label(new Rect(31, 28, 215, 26), "Taxi 01", heading);
        GUI.Label(new Rect(31, 55, 215, 25), phase switch
        {
            Phase.WaitingForCall => "Waiting for a call",
            Phase.DrivingToPickup => "En route to pickup",
            Phase.Boarding => "Passenger boarding",
            Phase.DrivingToDropoff => "En route to drop-off",
            Phase.Complete => "Trip complete",
            _ => string.Empty
        }, label);

        if (phase == Phase.Complete && GUI.Button(new Rect(31, 87, 100, 27), "Replay trip"))
            BeginTrip();
    }
}
