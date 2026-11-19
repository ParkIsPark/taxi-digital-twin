using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

internal static class TaxiDemandSmoke
{
    private const string Running = "TaxiDemandSmoke.Running";
    private static TaxiDemandSimulation simulation;
    private static double started;
    private static int inspectedTrips;

    public static void Run()
    {
        if (!Application.isBatchMode)
            throw new InvalidOperationException("Run this smoke test in Unity batch mode.");
        EditorSceneManager.OpenScene("Assets/Scenes/TaxiDemandCity.unity");
        SessionState.SetBool(Running, true);
        EditorApplication.EnterPlaymode();
    }

    [InitializeOnLoadMethod]
    private static void Register()
    {
        EditorApplication.playModeStateChanged += state =>
        {
            if (state != PlayModeStateChange.EnteredPlayMode || !SessionState.GetBool(Running, false))
                return;

            simulation = UnityEngine.Object.FindFirstObjectByType<TaxiDemandSimulation>();
            if (simulation == null)
            {
                Finish("The demand simulation is absent.");
                return;
            }
            started = EditorApplication.timeSinceStartup;
            inspectedTrips = 0;
            Time.timeScale = 6;
            EditorApplication.update += CheckEvents;
        };
    }

    private static void CheckEvents()
    {
        if (EditorApplication.timeSinceStartup - started > 45)
        {
            Finish($"No complete inter-point trip in 45 seconds. Calls {simulation.SpawnedCalls}, completed {simulation.CompletedTrips}.");
            return;
        }
        if (simulation.CompletedTrips == inspectedTrips)
            return;

        inspectedTrips = simulation.CompletedTrips;
        try
        {
            using var file = new FileStream(simulation.EventLogPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            using var reader = new StreamReader(file);
            var data = reader.ReadToEnd().Split('\n', StringSplitOptions.RemoveEmptyEntries)
                .Skip(1).Select(line => line.TrimEnd('\r').Split(','));
            foreach (var call in data.GroupBy(row => row[1]))
            {
                string[] stages = call.Select(row => row[0]).ToArray();
                if (!stages.SequenceEqual(new[] { "requested", "assigned", "picked_up", "dropped_off" }))
                    continue;

                string[] request = call.First();
                if (request[4] == request[5])
                    continue;

                Debug.Log($"Taxi demand smoke passed for {request[4]} → {request[5]}. Verified CSV: {simulation.EventLogPath}");
                Finish(null);
                return;
            }
        }
        catch (IOException failure)
        {
            Finish($"Could not read the live event CSV: {failure.Message}");
        }
    }

    private static void Finish(string failure)
    {
        EditorApplication.update -= CheckEvents;
        SessionState.EraseBool(Running);
        if (failure != null)
            Debug.LogError(failure);
        EditorApplication.Exit(failure == null ? 0 : 1);
    }
}
