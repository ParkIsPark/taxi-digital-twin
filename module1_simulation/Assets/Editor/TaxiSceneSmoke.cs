using System;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

internal static class TaxiSceneSmoke
{
    private const string ScenePath = "Assets/Scenes/TaxiCity.unity";
    private const string RunningKey = "TaxiSceneSmoke.Running";
    private static GameObject taxi;
    private static GameObject passenger;
    private static Vector3 startingPosition;
    private static Vector3 pickupStop;
    private static Vector3 dropoffStop;
    private static Vector3 passengerDropoff;
    private static bool boarded;
    private static double startTime;

    public static void Run()
    {
        if (!Application.isBatchMode)
            throw new InvalidOperationException("Run this smoke test in Unity batch mode.");
        if (AssetDatabase.LoadAssetAtPath<SceneAsset>(ScenePath) == null)
            throw new InvalidOperationException("TaxiCity scene is missing.");

        EditorSceneManager.OpenScene(ScenePath);
        SessionState.SetBool(RunningKey, true);
        EditorApplication.EnterPlaymode();
    }

    [InitializeOnLoadMethod]
    private static void Register()
    {
        EditorApplication.playModeStateChanged += OnPlayModeStateChanged;
    }

    private static void OnPlayModeStateChanged(PlayModeStateChange state)
    {
        if (state != PlayModeStateChange.EnteredPlayMode || !SessionState.GetBool(RunningKey, false))
            return;

        taxi = GameObject.Find("Taxi 01");
        passenger = GameObject.Find("Passenger 01");
        if (taxi == null || passenger == null)
        {
            Finish("The taxi or its waiting passenger is missing.");
            return;
        }

        startingPosition = taxi.transform.position;
        Transform route = GameObject.Find("Taxi 01 Trip").transform;
        pickupStop = route.GetChild(2).position;
        dropoffStop = route.GetChild(route.childCount - 1).position;
        passengerDropoff = GameObject.Find("Passenger Drop-off").transform.position;
        boarded = false;
        startTime = EditorApplication.timeSinceStartup;
        EditorApplication.update += ObserveTrip;
    }

    private static void ObserveTrip()
    {
        if (EditorApplication.timeSinceStartup - startTime > 30)
        {
            Finish(boarded ? "The passenger did not alight within 30 seconds."
                : "The passenger did not board within 30 seconds.");
            return;
        }

        if (boarded)
        {
            if (passenger.activeInHierarchy)
                Finish(Vector3.Distance(passengerDropoff, passenger.transform.position) < .1f &&
                    Vector3.Distance(dropoffStop, taxi.transform.position) < .1f
                    ? null : "The passenger reappeared at the pickup instead of the drop-off.");
            return;
        }

        if (passenger.activeInHierarchy)
            return;
        if (Vector3.Distance(startingPosition, taxi.transform.position) < 5 ||
            Vector3.Distance(pickupStop, taxi.transform.position) >= .1f)
            Finish("The passenger boarded before the taxi traveled to the pickup.");
        else
            boarded = true;
    }

    private static void Finish(string failure)
    {
        EditorApplication.update -= ObserveTrip;
        SessionState.EraseBool(RunningKey);
        if (failure == null)
            Debug.Log("Taxi scene smoke passed: the taxi picked up and dropped off its passenger.");
        else
            Debug.LogError(failure);

        EditorApplication.Exit(failure == null ? 0 : 1);
    }
}
