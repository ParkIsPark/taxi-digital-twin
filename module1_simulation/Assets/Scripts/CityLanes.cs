using System;
using System.Collections.Generic;
using UnityEngine;

internal readonly struct LaneWaypoint
{
    public readonly Vector3 Position;
    public readonly float SpeedLimit;
    public readonly int Junction;
    public readonly Vector3? MergeEnd;

    public LaneWaypoint(Vector3 position, float speedLimit, int junction = -1, Vector3? mergeEnd = null)
    {
        Position = position;
        SpeedLimit = speedLimit;
        Junction = junction;
        MergeEnd = mergeEnd;
    }
}

internal static class CityLanes
{
    private const float LaneOffset = 2.8f;
    private const float JunctionApproach = 15f;
    private const float CurbApproach = 12f;
    private const float TurnSpeed = 6f;
    private const float CurbSpeed = 4.5f;
    private static readonly float[] CrossStreets = { -224f, -94f, 92f, 223f };
    private static readonly float[] MainStreets = { -200f, -74f, 72f, 199f };
    // The map is arranged as a grid, but its painted lanes shift between blocks.
    private static readonly float[,] HorizontalCenters =
    {
        { -201.15f, -201.15f, -201.15f },
        { -71.55f, -71.55f, -69.55f },
        { 66.5f, 72.5f, 68.75f },
        { 199.2f, 199.2f, 199.2f }
    };
    private static readonly float[,] VerticalCenters =
    {
        { -224.5f, -224.4f, -225f },
        { -94f, -85f, -65.3f },
        { 85.5f, 85.4f, 82.25f },
        { 222f, 222f, 222f }
    };
    private static readonly Vector2Int West = Vector2Int.left;
    private static readonly Vector2Int[] Directions = { Vector2Int.left, Vector2Int.right, Vector2Int.up, Vector2Int.down };

    public static Vector3 CurbStop(DemandPoint point, float berth, bool dropoff) =>
        point.Stop + Vector3.right * (berth - (dropoff ? 28f : 0f));

    public static LaneWaypoint[] ToStop(Vector3 position, DemandPoint from, DemandPoint to, float berth, bool dropoff)
    {
        // All nine stops are on the north curb, so taxis approach and leave heading west.
        Vector3 stop = CurbStop(to, berth, dropoff);
        var path = new List<LaneWaypoint>();
        Vector2Int exit = JunctionBeside(from);
        Vector2Int targetBlock = JunctionBeside(to);
        float originLaneZ = WestboundLane(exit);
        float targetLaneZ = WestboundLane(targetBlock);
        float distanceWest = position.x - stop.x;
        if (exit == targetBlock && distanceWest >= 0)
        {
            if (distanceWest >= 2 * CurbApproach)
            {
                AddCurbShift(path, position, Road(position.x - CurbApproach, originLaneZ), departing: true);
                AddPickupApproach(path, stop, targetLaneZ);
            }
            else
            {
                path.Add(new LaneWaypoint(stop, CurbSpeed));
            }
            return path.ToArray();
        }

        Vector2Int entry = targetBlock + Vector2Int.right;
        var junctions = FindJunctions(exit, entry);
        AddCurbShift(path, position, Road(position.x - CurbApproach, originLaneZ), departing: true);
        for (int i = 0; i < junctions.Count; i++)
        {
            Vector2Int incoming = i == 0 ? West : junctions[i] - junctions[i - 1];
            Vector2Int outgoing = i + 1 == junctions.Count ? West : junctions[i + 1] - junctions[i];
            AddJunction(path, junctions[i], incoming, outgoing);
        }
        AddPickupApproach(path, stop, targetLaneZ);
        return path.ToArray();
    }

    public static LaneWaypoint[] TrafficCircuit(int westColumn, int southRow)
    {
        var corners = new[]
        {
            new Vector2Int(westColumn, southRow), new Vector2Int(westColumn, southRow + 1),
            new Vector2Int(westColumn + 1, southRow + 1), new Vector2Int(westColumn + 1, southRow)
        };
        var path = new List<LaneWaypoint>();
        for (int i = 0; i < corners.Length; i++)
        {
            Vector2Int corner = corners[i];
            AddJunction(path, corner, corner - corners[(i + 3) % 4], corners[(i + 1) % 4] - corner);
        }
        return path.ToArray();
    }

    private static Vector2Int JunctionBeside(DemandPoint point)
    {
        int column = Array.FindLastIndex(CrossStreets, x => x < point.Stop.x);
        int row = Array.IndexOf(MainStreets, point.StreetZ);
        if (column < 0 || column >= CrossStreets.Length - 1 || row < 0)
            throw new ArgumentException($"Stop {point.Id} does not lie on a mapped street.");
        return new Vector2Int(column, row);
    }

    private static List<Vector2Int> FindJunctions(Vector2Int from, Vector2Int to)
    {
        // The incoming direction is part of the state so a shortest route cannot make a U-turn.
        var start = (Junction: from, Direction: West);
        var open = new List<(Vector2Int Junction, Vector2Int Direction)> { start };
        var distance = new Dictionary<(Vector2Int, Vector2Int), float> { [start] = 0 };
        var previous = new Dictionary<(Vector2Int, Vector2Int), (Vector2Int Junction, Vector2Int Direction)>();
        var goal = start;
        float goalCost = float.PositiveInfinity;
        while (open.Count > 0)
        {
            int best = 0;
            for (int i = 1; i < open.Count; i++)
                if (distance[open[i]] < distance[open[best]])
                    best = i;
            var current = open[best];
            open.RemoveAt(best);
            if (distance[current] >= goalCost)
                break;

            if (current.Junction == to && current.Direction != Vector2Int.right)
            {
                float finishCost = distance[current] + TurnLength(current.Junction, current.Direction, West);
                if (finishCost < goalCost)
                {
                    goalCost = finishCost;
                    goal = current;
                }
            }

            foreach (Vector2Int direction in Directions)
            {
                Vector2Int junction = current.Junction + direction;
                if (direction == -current.Direction || junction.x < 0 || junction.x >= CrossStreets.Length ||
                    junction.y < 0 || junction.y >= MainStreets.Length)
                    continue;

                var next = (Junction: junction, Direction: direction);
                float cost = distance[current] + TurnLength(current.Junction, current.Direction, direction)
                    + Vector3.Distance(Port(current.Junction, direction, false), Port(junction, direction, true));
                if (distance.TryGetValue(next, out float oldCost) && cost >= oldCost)
                    continue;

                distance[next] = cost;
                previous[next] = current;
                if (!open.Contains(next))
                    open.Add(next);
            }
        }
        if (float.IsPositiveInfinity(goalCost))
            throw new InvalidOperationException($"No legal lane route from {from} to {to}.");

        var path = new List<Vector2Int> { to };
        while (previous.TryGetValue(goal, out var before))
        {
            path.Add(before.Junction);
            goal = before;
        }
        path.Reverse();
        return path;
    }

    private static void AddJunction(List<LaneWaypoint> path, Vector2Int junction, Vector2Int incoming, Vector2Int outgoing)
    {
        Vector3 entry = Port(junction, incoming, true);
        Vector3 exit = Port(junction, outgoing, false);
        int occupancy = junction.y * CrossStreets.Length + junction.x;
        path.Add(new LaneWaypoint(entry, float.PositiveInfinity));
        if (IsStraight(entry, exit, incoming, outgoing))
        {
            path.Add(new LaneWaypoint(exit, float.PositiveInfinity, occupancy));
            return;
        }

        for (int sample = 1; sample <= 8; sample++)
        {
            path.Add(new LaneWaypoint(Curve(entry, exit, incoming, outgoing, sample / 8f), TurnSpeed, occupancy));
        }
    }

    private static float TurnLength(Vector2Int junction, Vector2Int incoming, Vector2Int outgoing)
    {
        Vector3 entry = Port(junction, incoming, true);
        Vector3 exit = Port(junction, outgoing, false);
        if (IsStraight(entry, exit, incoming, outgoing))
            return Vector3.Distance(entry, exit);
        float length = 0;
        Vector3 last = entry;
        for (int sample = 1; sample <= 8; sample++)
        {
            Vector3 position = Curve(entry, exit, incoming, outgoing, sample / 8f);
            length += Vector3.Distance(last, position);
            last = position;
        }
        return length;
    }

    private static bool IsStraight(Vector3 entry, Vector3 exit, Vector2Int incoming, Vector2Int outgoing) =>
        incoming == outgoing && Mathf.Abs(Vector3.Dot(exit - entry, Right(incoming))) < .01f;

    private static Vector3 Curve(Vector3 entry, Vector3 exit, Vector2Int incoming, Vector2Int outgoing, float t)
    {
        float handle = Vector3.Distance(entry, exit) * (incoming == outgoing ? .36f : .43f);
        Vector3 a = Vector3.Lerp(entry, entry + Direction(incoming) * handle, t);
        Vector3 b = Vector3.Lerp(entry + Direction(incoming) * handle, exit - Direction(outgoing) * handle, t);
        Vector3 c = Vector3.Lerp(exit - Direction(outgoing) * handle, exit, t);
        return Vector3.Lerp(Vector3.Lerp(a, b, t), Vector3.Lerp(b, c, t), t);
    }

    private static Vector3 Port(Vector2Int junction, Vector2Int direction, bool entering)
    {
        float centerX = (VerticalCenters[junction.x, Mathf.Max(0, junction.y - 1)]
            + VerticalCenters[junction.x, Mathf.Min(2, junction.y)]) * .5f;
        float centerZ = (HorizontalCenters[junction.y, Mathf.Max(0, junction.x - 1)]
            + HorizontalCenters[junction.y, Mathf.Min(2, junction.x)]) * .5f;
        Vector2Int adjacent = junction + (entering ? -direction : direction);
        float offset = LaneOffset;
        if (direction.x != 0)
        {
            centerZ = HorizontalCenters[junction.y, Mathf.Min(junction.x, adjacent.x)];
            offset = HorizontalLaneOffset(junction.y);
        }
        else
        {
            centerX = VerticalCenters[junction.x, Mathf.Min(junction.y, adjacent.y)];
        }
        return Road(centerX, centerZ) + Direction(direction) * (entering ? -JunctionApproach : JunctionApproach)
            + Right(direction) * offset;
    }

    private static float WestboundLane(Vector2Int block) =>
        HorizontalCenters[block.y, block.x] + HorizontalLaneOffset(block.y);

    private static float HorizontalLaneOffset(int row) => row == 0 ? 1.7f : LaneOffset;

    private static void AddPickupApproach(List<LaneWaypoint> path, Vector3 stop, float laneZ)
    {
        Vector3 merge = Road(stop.x + CurbApproach, laneZ);
        path.Add(new LaneWaypoint(merge, float.PositiveInfinity));
        AddCurbShift(path, merge, stop);
    }

    private static void AddCurbShift(List<LaneWaypoint> path, Vector3 start, Vector3 end, bool departing = false)
    {
        for (int sample = 1; sample <= 5; sample++)
        {
            float t = sample / 5f;
            Vector3 position = Vector3.Lerp(start, end, t);
            position.z = Mathf.Lerp(start.z, end.z, t * t * (3f - 2f * t));
            path.Add(new LaneWaypoint(position, CurbSpeed, mergeEnd: departing && sample == 1 ? end : null));
        }
    }

    private static Vector3 Right(Vector2Int direction) => new Vector3(direction.y, 0, -direction.x);
    private static Vector3 Direction(Vector2Int direction) => new Vector3(direction.x, 0, direction.y);
    private static Vector3 Road(float x, float z) => new Vector3(x, .04f, z);
}
