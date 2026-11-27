using System.Collections.Generic;
using UnityEngine;

internal sealed class JunctionTraffic
{
    private readonly Dictionary<int, Transform> occupants = new();

    public bool IsClear(int junction, Transform car) =>
        !occupants.TryGetValue(junction, out Transform owner) || owner == car;

    public void Enter(int junction, Transform car) => occupants.Add(junction, car);
    public void Leave(int junction) => occupants.Remove(junction);
}

internal sealed class LaneDrive
{
    private const float Acceleration = 3.2f;
    private const float Braking = 5f;
    private const float FollowingGap = 6.7f;
    private LaneWaypoint[] route;
    private int next;
    private float speed;
    private bool loop;
    private int occupiedJunction = -1;

    public float Speed => speed;

    public void Begin(LaneWaypoint[] waypoints)
    {
        route = waypoints;
        next = 0;
        speed = 0;
        loop = false;
        occupiedJunction = -1;
    }

    public void BeginLoop(Transform car, LaneWaypoint[] waypoints, float fraction)
    {
        Begin(waypoints);
        loop = true;
        float distance = 0;
        for (int i = 0; i < route.Length; i++)
            distance += Vector3.Distance(route[i].Position, route[(i + 1) % route.Length].Position);

        float offset = distance * fraction;
        for (int i = 0; i < route.Length; i++)
        {
            int end = (i + 1) % route.Length;
            Vector3 from = route[i].Position;
            Vector3 to = route[end].Position;
            float length = Vector3.Distance(from, to);
            if (offset <= length || i == route.Length - 1)
            {
                if (route[end].Junction >= 0)
                {
                    while (route[i].Junction >= 0)
                        i--;
                    next = i;
                    from = route[(i + route.Length - 1) % route.Length].Position;
                    to = route[i].Position;
                    car.SetPositionAndRotation(Vector3.MoveTowards(to, from, 5f), Quaternion.LookRotation(to - from));
                    return;
                }
                next = end;
                car.SetPositionAndRotation(Vector3.Lerp(from, to, offset / length), Quaternion.LookRotation(to - from));
                return;
            }
            offset -= length;
        }
    }

    internal enum FrameCause { Merge, Junction, Following, RouteLimited, Regular }

    public bool Advance(Transform car, float topSpeed, IReadOnlyList<Transform> roadUsers, JunctionTraffic junctions) =>
        Advance(car, topSpeed, roadUsers, junctions, Time.deltaTime, out _);

    public bool Advance(Transform car, float topSpeed, IReadOnlyList<Transform> roadUsers, JunctionTraffic junctions,
        float deltaTime, out FrameCause cause)
    {
        if (next == 0 && speed == 0f && route[0].MergeEnd is Vector3 merge &&
            HasTrafficAtCurbMerge(car, merge, roadUsers))
        {
            cause = FrameCause.Merge;
            return false;
        }
        Vector3 heading = (route[next].Position - car.position).normalized;
        float limit = BrakeForRoute(car.position, topSpeed);
        float clearance = route[next].Junction < 0 && float.IsPositiveInfinity(route[next].SpeedLimit)
            ? ClearanceAhead(car, heading, roadUsers)
            : float.PositiveInfinity;
        int following = (next + 1) % route.Length;
        int junctionAhead = route[following].Junction;
        cause = limit < topSpeed ? FrameCause.RouteLimited : FrameCause.Regular;
        bool junctionLimits = false;
        if (route[next].Junction < 0 && (loop || following > next) && junctionAhead >= 0 &&
            !junctions.IsClear(junctionAhead, car))
        {
            float junctionClearance = Vector3.Distance(car.position, route[next].Position);
            junctionLimits = junctionClearance <= clearance;
            clearance = Mathf.Min(clearance, junctionClearance);
        }
        if (!float.IsPositiveInfinity(clearance))
        {
            float trafficLimit = Mathf.Sqrt(2f * Braking * clearance);
            if (trafficLimit < limit) cause = junctionLimits ? FrameCause.Junction : FrameCause.Following;
            limit = Mathf.Min(limit, trafficLimit);
        }

        speed = Mathf.MoveTowards(speed, limit, (speed > limit ? Braking : Acceleration) * deltaTime);
        float travel = Mathf.Min(speed * deltaTime, clearance);
        if (travel < speed * deltaTime) cause = junctionLimits ? FrameCause.Junction : FrameCause.Following;
        while (true)
        {
            int junction = route[next].Junction;
            if (junction >= 0 && occupiedJunction != junction)
            {
                if (!junctions.IsClear(junction, car))
                {
                    cause = FrameCause.Junction;
                    speed = 0;
                    return false;
                }
                junctions.Enter(junction, car);
                occupiedJunction = junction;
            }
            Vector3 target = route[next].Position;
            float distance = Vector3.Distance(car.position, target);
            if (distance > travel)
            {
                if (travel > 0)
                {
                    Vector3 direction = (target - car.position).normalized;
                    car.rotation = Quaternion.RotateTowards(car.rotation, Quaternion.LookRotation(direction), 180f * deltaTime);
                    car.position += direction * travel;
                }
                return false;
            }

            car.position = target;
            travel -= distance;
            next++;
            if (occupiedJunction >= 0 && (next == route.Length || route[next].Junction != occupiedJunction))
            {
                junctions.Leave(occupiedJunction);
                occupiedJunction = -1;
            }
            if (next == route.Length)
            {
                if (!loop)
                {
                    speed = 0;
                    return true;
                }
                next = 0;
            }
        }
    }

    private float BrakeForRoute(Vector3 position, float topSpeed)
    {
        float targetSpeed = Mathf.Min(topSpeed, route[next].SpeedLimit);
        float distance = Vector3.Distance(position, route[next].Position);
        int remaining = loop ? route.Length - 1 : route.Length - next - 1;
        for (int step = 1; step <= remaining; step++)
        {
            int i = (next + step) % route.Length;
            float cap = route[i].SpeedLimit;
            targetSpeed = Mathf.Min(targetSpeed, Mathf.Sqrt(cap * cap + 2f * Braking * distance));
            distance += Vector3.Distance(route[(i + route.Length - 1) % route.Length].Position, route[i].Position);
        }

        if (!loop)
            targetSpeed = Mathf.Min(targetSpeed, Mathf.Max(.35f, Mathf.Sqrt(2f * Braking * distance)));
        return targetSpeed;
    }

    private static float ClearanceAhead(Transform car, Vector3 heading, IReadOnlyList<Transform> roadUsers)
    {
        float clearance = float.PositiveInfinity;
        foreach (Transform other in roadUsers)
        {
            if (other == car || Vector3.Dot(other.forward, heading) < .96f)
                continue;

            Vector3 offset = other.position - car.position;
            float forward = Vector3.Dot(offset, heading);
            if (forward > 0 && forward < 24f && (offset - heading * forward).sqrMagnitude < 2.6f * 2.6f)
                clearance = Mathf.Min(clearance, Mathf.Max(0f, forward - FollowingGap));
        }
        return clearance;
    }

    private static bool HasTrafficAtCurbMerge(Transform car, Vector3 merge, IReadOnlyList<Transform> roadUsers)
    {
        foreach (Transform other in roadUsers)
            if (other != car && BlocksCurbMerge(car.position, merge, other.position, other.forward))
                return true;

        return false;
    }

    internal static bool BlocksCurbMerge(Vector3 start, Vector3 merge, Vector3 other, Vector3 otherHeading) =>
        Vector3.Dot(otherHeading, Vector3.left) > .85f && Mathf.Abs(other.z - merge.z) < 1.8f &&
        other.x >= merge.x - FollowingGap && other.x <= start.x + 22f;
}
