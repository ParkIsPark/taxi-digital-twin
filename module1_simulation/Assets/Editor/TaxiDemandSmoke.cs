using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;

internal static class TaxiDemandSmoke
{
    private const string Running = "TaxiDemandSmoke.Running";
    private const string EvidencePath = "TaxiDemandSmoke.EvidencePath";
    private static TaxiDemandSimulation simulation;
    private static double started;
    private static int inspectedTrips;

    public static void Run()
    {
        if (!Application.isBatchMode)
            throw new InvalidOperationException("Run this smoke test in Unity batch mode.");

        try
        {
            SessionState.SetString(EvidencePath, GetEvidencePath());
        }
        catch (Exception failure)
        {
            Finish($"Invalid -taxiEvidenceImage: {failure.Message}");
            return;
        }

        EditorSceneManager.OpenScene("Assets/Scenes/TaxiDemandCity.unity");
        SessionState.SetBool(Running, true);
        EditorApplication.EnterPlaymode();
    }

    private static string GetEvidencePath()
    {
        string[] args = Environment.GetCommandLineArgs();
        string path = null;
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] != "-taxiEvidenceImage")
                continue;
            if (path != null || i + 1 >= args.Length)
                throw new ArgumentException("Specify the flag once, followed by an absolute .png pathname.");

            path = args[++i];
            if (!Path.IsPathFullyQualified(path) ||
                !string.Equals(Path.GetExtension(path), ".png", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Expected an absolute .png pathname.");
            Path.GetFullPath(path); // Also reject invalid path characters or syntax.
        }
        return path ?? "";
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

                string evidencePath = SessionState.GetString(EvidencePath, "");
                if (evidencePath.Length != 0)
                {
                    try
                    {
                        CaptureEvidence(evidencePath);
                    }
                    catch (Exception failure)
                    {
                        Finish($"Could not capture taxi evidence image '{evidencePath}': {failure.Message}");
                        return;
                    }
                }

                string evidenceLog = evidencePath.Length == 0 ? "" : $" Evidence image: {evidencePath}";
                Debug.Log($"Taxi demand smoke passed for {request[4]} → {request[5]}. Verified CSV: {simulation.EventLogPath}{evidenceLog}");
                Finish(null);
                return;
            }
        }
        catch (IOException failure)
        {
            Finish($"Could not read the live event CSV: {failure.Message}");
        }
    }

    internal static void CaptureEvidence(string path)
    {
        Camera camera = Camera.main;
        if (camera == null)
            throw new InvalidOperationException("The scene has no MainCamera.");

        RenderTexture previous = RenderTexture.active;
        RenderTexture target = null;
        Texture2D image = null;
        try
        {
            target = RenderTexture.GetTemporary(1400, 1020, 24, RenderTextureFormat.ARGB32);
            var request = new RenderPipeline.StandardRequest { destination = target };
            if (!RenderPipeline.SupportsRenderRequest(camera, request))
                throw new InvalidOperationException("The render pipeline does not support a standard render request for MainCamera.");

            RenderPipeline.SubmitRenderRequest(camera, request);
            RenderTexture.active = target;
            image = new Texture2D(1400, 1020, TextureFormat.RGB24, false);
            image.ReadPixels(new Rect(0, 0, 1400, 1020), 0, 0);
            image.Apply();
            File.WriteAllBytes(path, image.EncodeToPNG());
        }
        finally
        {
            RenderTexture.active = previous;
            if (image != null)
                UnityEngine.Object.DestroyImmediate(image);
            if (target != null)
                RenderTexture.ReleaseTemporary(target);
        }
    }

    private static void Finish(string failure)
    {
        EditorApplication.update -= CheckEvents;
        SessionState.EraseBool(Running);
        SessionState.EraseString(EvidencePath);
        if (failure != null)
            Debug.LogError(failure);
        EditorApplication.Exit(failure == null ? 0 : 1);
    }
}
