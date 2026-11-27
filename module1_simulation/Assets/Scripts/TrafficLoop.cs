using System.Collections.Generic;
using UnityEngine;

public sealed class TrafficLoop : MonoBehaviour
{
    [SerializeField] private Transform route;
    [SerializeField] private int nextWaypoint;
    [SerializeField, Min(0.1f)] private float speed = 7f;
    private LaneDrive laneDrive;
    private IReadOnlyList<Transform> roadUsers;
    private JunctionTraffic junctions;
    private Animator[] animations;

    internal void FollowLanes(LaneWaypoint[] loop, float start, IReadOnlyList<Transform> vehicles, JunctionTraffic traffic)
    {
        roadUsers = vehicles;
        junctions = traffic;
        animations = GetComponentsInChildren<Animator>();
        laneDrive = new LaneDrive();
        laneDrive.BeginLoop(transform, loop, start);
    }

    private void Update()
    {
        if (laneDrive != null)
        {
            laneDrive.Advance(transform, speed, roadUsers, junctions);
            foreach (Animator animation in animations)
                animation.speed = laneDrive.Speed / 7f;
            return;
        }

        Vector3 target = route.GetChild(nextWaypoint).position;
        RoadMotion.Move(transform, target, speed);
        if (transform.position == target)
            nextWaypoint = (nextWaypoint + 1) % route.childCount;
    }
}

internal static class RoadMotion
{
    public static void Move(Transform vehicle, Vector3 target, float speed)
    {
        Vector3 heading = target - vehicle.position;
        if (heading.sqrMagnitude < 0.000001f)
        {
            vehicle.position = target;
            return;
        }

        float frameTime = Time.deltaTime;
        vehicle.rotation = Quaternion.RotateTowards(vehicle.rotation, Quaternion.LookRotation(heading), 270f * frameTime);
        vehicle.position = Vector3.MoveTowards(vehicle.position, target, speed * frameTime);
    }
}
