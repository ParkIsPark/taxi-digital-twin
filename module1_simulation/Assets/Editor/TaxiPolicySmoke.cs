using System;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

[InitializeOnLoad]
internal static class TaxiPolicySmoke
{
    private const string Running = "TaxiPolicySmoke.Running";
    private const string Image = "TaxiPolicySmoke.Image";
    private const string Mode = "TaxiPolicySmoke.Mode";
    private const string Started = "TaxiPolicySmoke.Started";
    private const string Captured = "TaxiPolicySmoke.Captured";
    private const string DashboardSnapshot = "TaxiPolicySmoke.DashboardSnapshot";
    private const string FrameMinutes = "TaxiPolicySmoke.FrameMinutes";
    private const string FrameOutput = "TaxiPolicySmoke.FrameOutput";
    private const string FrameCount = "TaxiPolicySmoke.FrameCount";
    private const string FrameRecords = "TaxiPolicySmoke.FrameRecords";
    private const string FrameFleet = "TaxiPolicySmoke.FrameFleet";
    private const string FrameHeader = "requested_minute,actual_minute,taxi,x,y,z,state,location\n";
    private static TaxiDemandSimulation simulation;
    private static bool finishing;
    private static string loggedFailure;
    private static double snapshotPlayStarted = -1;
    private static double snapshotRequestedAt;
    private static int snapshotRequestedFrame;
    private static bool snapshotRequested;
    private static bool snapshotCaptured;

    static TaxiPolicySmoke()
    {
        EditorApplication.update += Check;
        Application.logMessageReceived += OnLog;
    }

    public static void CheckRemainingDemand()
    {
        try
        {
            if (!Application.isBatchMode || EditorApplication.isPlayingOrWillChangePlaymode)
                throw new InvalidOperationException("Remaining demand check requires batch Edit Mode.");

            double Adjacent(double value, long offset) =>
                BitConverter.Int64BitsToDouble(BitConverter.DoubleToInt64Bits(value) + offset);
            void Expect(double[] buckets, double eta, int count, double sum, bool passes,
                int idle = 0, int inbound = 0, double? expectedResidual = null)
            {
                bool actual = TaxiDemandSimulation.TestSumRemaining(buckets, eta, idle, inbound,
                    out int included, out double remaining, out double residual);
                if (actual != passes || included != count || remaining != sum || residual != (expectedResidual ?? sum))
                    throw new InvalidOperationException(FormattableString.Invariant(
                        $"Remaining demand mismatch at ETA {eta:R}: {included} buckets, sum {remaining:R}, residual {residual:R}, pass {actual}."));
            }

            double[] buckets = { 1, 2, 4, 8, 16, 32 };
            Expect(buckets, 0, 6, 63, true);
            Expect(buckets, Adjacent(0, 1), 5, 62, true);
            Expect(buckets, 5, 5, 62, true);
            Expect(buckets, Adjacent(5, 1), 4, 60, true);
            Expect(buckets, 10, 4, 60, true);
            Expect(buckets, Adjacent(10, 1), 3, 56, true);
            Expect(buckets, 25, 1, 32, true);
            Expect(buckets, Adjacent(25, 1), 0, 0, false);
            Expect(buckets, 30, 0, 0, false);
            Expect(new double[] { 1, 0, 0, 0, 0, 0 }, 5, 5, 0, false);
            Expect(new double[] { 0, 0, 0, 0, 0, .08 }, 25, 1, .08, true);
            double below = Adjacent(.08, -1);
            Expect(new double[] { 0, 0, 0, 0, 0, below }, 25, 1, below, false);
            Expect(buckets, 5, 5, 62, true, idle: 2, inbound: 3, expectedResidual: 57);
            Debug.Log("Taxi remaining demand check passed.");
        }
        catch (Exception failure)
        {
            Debug.LogError("Taxi remaining demand check failed: " + failure);
            EditorApplication.Exit(1);
            return;
        }
        EditorApplication.Exit(0);
    }

    public static void ProbeRoutes()
    {
        try
        {
            if (!Application.isBatchMode || EditorApplication.isPlayingOrWillChangePlaymode)
                throw new InvalidOperationException("Route probe requires batch Edit Mode.");
            string output = Option(Environment.GetCommandLineArgs(), "-taxiProbeOut", true);
            if (!Path.IsPathFullyQualified(output) || !string.Equals(Path.GetExtension(output), ".csv", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Expected an absolute -taxiProbeOut CSV path.");
            output = Path.GetFullPath(output);
            if (File.Exists(output) || Directory.Exists(output)) throw new IOException("Route probe output already exists.");
            var scene = EditorSceneManager.OpenScene("Assets/Scenes/TaxiDemandCity.unity");
            TaxiDemandSimulation demand = null;
            foreach (var root in scene.GetRootGameObjects())
                foreach (var candidate in root.GetComponentsInChildren<TaxiDemandSimulation>(true))
                {
                    if (demand != null) throw new InvalidOperationException("Multiple demand simulations in probe scene.");
                    demand = candidate;
                }
            if (demand == null) throw new InvalidOperationException("Demand simulation missing from probe scene.");
            demand.WriteRouteProbe(output);
            Debug.Log("Taxi route probe completed (216 rows).");
        }
        catch (Exception failure)
        {
            Debug.LogError("Taxi route probe failed: " + failure);
            EditorApplication.Exit(1);
            return;
        }
        EditorApplication.Exit(0);
    }

    public static void Run()
    {
        try
        {
            if (!Application.isBatchMode) throw new InvalidOperationException("Policy smoke requires batch mode.");
            string[] args = Environment.GetCommandLineArgs();
            string mode = Option(args, "-taxiLoopMode", true);
            string url = Option(args, "-taxiLoopUrl", true);
            string output = Option(args, "-taxiLoopOut", true);
            string image = Option(args, "-taxiLoopImage", false);
            string dashboard = Option(args, "-taxiLoopDashboardSnapshot", false);
            string frames = Option(args, "-taxiLoopFrameMinutes", false);
            if (mode != "baseline" && mode != "policy") throw new ArgumentException("Invalid policy mode.");
            ValidateEndpointAndOutput(url, output);
            ValidatePng(image, "Image");
            ValidatePng(dashboard, "Dashboard snapshot");
            if (image != null && dashboard != null &&
                string.Equals(Path.GetFullPath(image), Path.GetFullPath(dashboard),
                    Application.platform == RuntimePlatform.WindowsEditor ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal))
                throw new ArgumentException("Image and dashboard snapshot must use different paths.");
            if (frames != null) ValidateFrames(frames, output, image, dashboard);
            SessionState.SetString(FrameMinutes, frames ?? "");
            SessionState.SetString(FrameOutput, frames == null ? "" : Path.GetFullPath(output));
            SessionState.SetInt(FrameCount, 0);
            SessionState.SetString(FrameRecords, "");
            SessionState.SetString(FrameFleet, "");
            SessionState.SetString(Mode, mode);
            SessionState.SetString(Image, image ?? "");
            SessionState.SetString(DashboardSnapshot, dashboard ?? "");
            SessionState.SetBool(Captured, false);
            SessionState.SetFloat(Started, (float)EditorApplication.timeSinceStartup);
            SessionState.SetBool(Running, true);
            EditorSceneManager.OpenScene("Assets/Scenes/TaxiDemandCity.unity");
            if (dashboard != null) OpenGameView();
            EditorApplication.EnterPlaymode();
        }
        catch (Exception failure) { Finish(failure.ToString()); }
    }

    // The loop itself reads these command-line arguments in Play mode. This launcher
    // does not start the batch watchdog or close the Editor when the loop finishes.
    public static void OpenInteractive()
    {
        try
        {
            if (Application.isBatchMode) throw new InvalidOperationException("Interactive policy mode requires a non-batch Editor.");
            if (EditorApplication.isPlayingOrWillChangePlaymode)
                throw new InvalidOperationException("Exit Play mode before opening the interactive policy scene.");
            string[] args = Environment.GetCommandLineArgs();
            if (Option(args, "-taxiLoopMode", true) != "policy")
                throw new ArgumentException("Interactive mode requires -taxiLoopMode policy.");
            if (Option(args, "-taxiLoopInteractive", true) != "true")
                throw new ArgumentException("Interactive mode requires -taxiLoopInteractive true.");
            ValidateEndpointAndOutput(Option(args, "-taxiLoopUrl", true), Option(args, "-taxiLoopOut", true));
            EditorSceneManager.OpenScene("Assets/Scenes/TaxiDemandCity.unity");
            OpenGameView();
            EditorApplication.EnterPlaymode();
        }
        catch (Exception failure) { Debug.LogError("Interactive taxi policy launch failed: " + failure); }
    }

    private static int[] ParseFrameMinutes(string value)
    {
        string[] parts = value.Split(',');
        if (parts.Length == 0 || parts.Length > 8) throw new ArgumentException("Frame minutes require 1 to 8 ticks.");
        var minutes = new int[parts.Length];
        for (int i = 0; i < parts.Length; i++)
        {
            if (!int.TryParse(parts[i], NumberStyles.None, CultureInfo.InvariantCulture, out int minute) ||
                minute < 425 || minute > 1350 || minute % 5 != 0 || (i > 0 && minute <= minutes[i - 1]))
                throw new ArgumentException("Frame minutes must be strictly ascending 5-minute ticks from 425 to 1350.");
            minutes[i] = minute;
        }
        return minutes;
    }

    private static string FramePath(string output, int minute) =>
        Path.Combine(output, "frame-" + minute.ToString(CultureInfo.InvariantCulture) + ".png");

    private static void ValidateFrames(string value, string output, string image, string dashboard)
    {
        int[] minutes = ParseFrameMinutes(value);
        output = Path.GetFullPath(output);
        var comparison = Application.platform == RuntimePlatform.WindowsEditor ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
        string telemetry = Path.Combine(output, "frame-telemetry.csv");
        if (File.Exists(telemetry) || Directory.Exists(telemetry)) throw new IOException("Frame telemetry already exists.");
        foreach (int minute in minutes)
        {
            string path = FramePath(output, minute);
            if (File.Exists(path) || Directory.Exists(path)) throw new IOException("Frame output already exists: " + path);
            if ((image != null && string.Equals(path, Path.GetFullPath(image), comparison)) ||
                (dashboard != null && string.Equals(path, Path.GetFullPath(dashboard), comparison)))
                throw new ArgumentException("Frame output conflicts with another screenshot.");
        }
    }

    private static void ValidateEndpointAndOutput(string url, string output)
    {
        if (!Uri.TryCreate(url, UriKind.Absolute, out Uri uri) || uri.Scheme != "http" || uri.Host != "127.0.0.1" ||
            uri.Port <= 0 || uri.AbsolutePath != "/tick" || uri.Query.Length != 0 || uri.Fragment.Length != 0 || uri.UserInfo.Length != 0)
            throw new ArgumentException("Invalid loopback endpoint.");
        if (!Path.IsPathFullyQualified(output)) throw new ArgumentException("Output directory must be absolute.");
        Path.GetFullPath(output);
    }

    private static void ValidatePng(string path, string label)
    {
        if (path == null) return;
        if (!Path.IsPathFullyQualified(path) || !string.Equals(Path.GetExtension(path), ".png", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException(label + " must be an absolute PNG path.");
        Path.GetFullPath(path);
    }

    private static void OpenGameView()
    {
        Type gameView = typeof(EditorWindow).Assembly.GetType("UnityEditor.GameView");
        if (gameView == null) throw new InvalidOperationException("Unity Game View is unavailable.");
        EditorWindow.GetWindow(gameView).Show();
        EditorWindow.GetWindow(gameView).Focus();
    }

    private static string Option(string[] args, string flag, bool required)
    {
        string value = null;
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] != flag) continue;
            if (value != null || i + 1 >= args.Length || args[i + 1].StartsWith("-", StringComparison.Ordinal))
                throw new ArgumentException("Invalid or duplicate " + flag);
            value = args[++i];
        }
        if (required && value == null) throw new ArgumentException("Missing " + flag);
        return value;
    }

    private static void OnLog(string message, string stack, LogType type)
    {
        if (!SessionState.GetBool(Running, false) || finishing) return;
        // Unity Editor search startup indexing is outside smoke validation.
        if (type == LogType.Exception &&
            message?.StartsWith("ArgumentOutOfRangeException: Index was out of range", StringComparison.Ordinal) == true &&
            stack?.Contains("UnityEditor.Search.SearchDatabase", StringComparison.Ordinal) == true &&
            stack?.Contains("UnityEditor.Search.SearchInit.IndexationOnStartup", StringComparison.Ordinal) == true)
            return;
        if (type == LogType.Error || type == LogType.Exception || type == LogType.Assert)
            loggedFailure = message + "\n" + stack;
    }

    private static void Check()
    {
        if (!SessionState.GetBool(Running, false) || finishing) return;
        try
        {
            if (loggedFailure != null) { Finish(loggedFailure); return; }
            if (EditorApplication.timeSinceStartup - SessionState.GetFloat(Started, 0) > 900)
            { Finish("Policy experiment watchdog expired."); return; }
            if (!EditorApplication.isPlaying) return;
            if (simulation == null) simulation = UnityEngine.Object.FindFirstObjectByType<TaxiDemandSimulation>();
            if (simulation == null) { Finish("Demand simulation missing from scene."); return; }
            if (simulation.ExperimentFailure != null) { Finish(simulation.ExperimentFailure); return; }
            CheckFrames();
            string image = SessionState.GetString(Image, "");
            if (SessionState.GetString(Mode, "") == "policy" && image.Length != 0 &&
                !SessionState.GetBool(Captured, false) && simulation.MovingRepositionEvidence)
            {
                TaxiDemandSmoke.CaptureEvidence(image);
                SessionState.SetBool(Captured, true);
            }
            string dashboard = SessionState.GetString(DashboardSnapshot, "");
            if (dashboard.Length != 0 && !CheckDashboardSnapshot(dashboard)) return;
            if (!simulation.ExperimentFinished) return;
            VerifyFrames(true);
            if (SessionState.GetString(Mode, "") == "policy" && image.Length != 0 && !SessionState.GetBool(Captured, false))
            { Finish("No moving reposition was available for evidence."); return; }
            Finish(null);
        }
        catch (Exception failure) { Finish(failure.ToString()); }
    }

    // Capture only at an exact simulation boundary. Do not label a later frame
    // as the requested tick if the Editor missed it or the policy is still pending.
    private static void CheckFrames()
    {
        string config = SessionState.GetString(FrameMinutes, "");
        if (config.Length == 0) return;
        int[] minutes = ParseFrameMinutes(config);
        int count = SessionState.GetInt(FrameCount, 0);
        if (count < 0 || count > minutes.Length) throw new InvalidOperationException("Invalid frame capture progress.");
        if (count == minutes.Length) return;
        int requested = minutes[count];
        bool ready = simulation.TryFrameObservation(requested, out double actual, out string[] ids, out string[] rows);
        if (actual > requested) throw new InvalidOperationException($"Missed frame {requested}; actual clock is {actual:R}.");
        if (!ready) return;
        if (actual != requested || ids.Length != 3 || rows.Length != 3)
            throw new InvalidOperationException("Frame observation did not match the requested tick and fleet.");
        string fleet = "";
        foreach (string id in ids) fleet += id.Length.ToString(CultureInfo.InvariantCulture) + ":" + id;
        string previousFleet = SessionState.GetString(FrameFleet, "");
        if (count != 0 && previousFleet != fleet) throw new InvalidOperationException("Frame fleet IDs changed.");
        VerifyFrames(false);
        string output = SessionState.GetString(FrameOutput, "");
        string path = FramePath(output, requested);
        if (File.Exists(path) || Directory.Exists(path)) throw new IOException("Frame output already exists: " + path);
        TaxiDemandSmoke.CaptureEvidence(path);
        if (!IsPng(path)) throw new IOException("Frame capture did not produce a valid PNG: " + path);
        string records = SessionState.GetString(FrameRecords, "");
        var addition = new StringBuilder();
        foreach (string row in rows) addition.Append(row).Append('\n');
        string telemetry = Path.Combine(output, "frame-telemetry.csv");
        using (var file = new FileStream(telemetry, count == 0 ? FileMode.CreateNew : FileMode.Append, FileAccess.Write, FileShare.Read))
        using (var writer = new StreamWriter(file, new UTF8Encoding(false)))
        {
            if (count == 0) writer.Write(FrameHeader);
            writer.Write(addition.ToString());
        }
        SessionState.SetString(FrameRecords, records + addition);
        SessionState.SetString(FrameFleet, fleet);
        SessionState.SetInt(FrameCount, count + 1);
        VerifyFrames(false);
    }

    private static void VerifyFrames(bool requireAll)
    {
        string config = SessionState.GetString(FrameMinutes, "");
        if (config.Length == 0) return;
        int[] minutes = ParseFrameMinutes(config);
        int count = SessionState.GetInt(FrameCount, 0);
        if (count < 0 || count > minutes.Length || (requireAll && count != minutes.Length))
            throw new InvalidOperationException("Not all requested frames were captured.");
        string output = SessionState.GetString(FrameOutput, "");
        string telemetry = Path.Combine(output, "frame-telemetry.csv");
        string records = SessionState.GetString(FrameRecords, "");
        if (count == 0)
        {
            if (records.Length != 0 || File.Exists(telemetry) || Directory.Exists(telemetry))
                throw new InvalidOperationException("Unexpected frame telemetry before first capture.");
            return;
        }
        if (SessionState.GetString(FrameFleet, "").Length == 0 || !File.Exists(telemetry) ||
            File.ReadAllText(telemetry, Encoding.UTF8) != FrameHeader + records)
            throw new InvalidOperationException("Frame telemetry does not match the captured records.");
        for (int i = 0; i < count; i++)
            if (!IsPng(FramePath(output, minutes[i])))
                throw new InvalidOperationException("Missing or invalid requested frame " + minutes[i] + ".");
    }

    // ScreenCapture requests the rendered player frame, including OnGUI, rather
    // than a camera-only render. It is asynchronous and may not work in a
    // headless batch Editor; a valid PNG alone cannot prove the overlay is visible.
    private static bool CheckDashboardSnapshot(string path)
    {
        if (snapshotCaptured) return true;
        double now = EditorApplication.timeSinceStartup;
        if (snapshotPlayStarted < 0) snapshotPlayStarted = now;
        if (!snapshotRequested)
        {
            if (simulation.ExperimentFinished)
                throw new InvalidOperationException("Experiment finished before a dashboard snapshot could be requested.");
            if (simulation.SpawnedCalls < 2 && now - snapshotPlayStarted < 3) return false;
            string directory = Path.GetDirectoryName(path);
            if (!Directory.Exists(directory))
                throw new DirectoryNotFoundException("Dashboard snapshot directory does not exist: " + directory);
            // Remove a previous result so it cannot be mistaken for this capture.
            if (File.Exists(path)) File.Delete(path);
            snapshotRequested = true;
            snapshotRequestedAt = now;
            snapshotRequestedFrame = Time.frameCount;
            ScreenCapture.CaptureScreenshot(path);
            return false;
        }
        if (Time.frameCount > snapshotRequestedFrame && IsPng(path))
        {
            snapshotCaptured = true;
            Debug.Log("Dashboard screenshot saved: " + path +
                ". Batch rendering may omit the Game View or OnGUI; inspect the PNG, or use OpenInteractive and verify the live Game View manually.");
            return true;
        }
        if (now - snapshotRequestedAt > 10)
            throw new InvalidOperationException("Dashboard Game View capture did not produce a PNG after a frame. " +
                "Batch/headless rendering may not support ScreenCapture; use OpenInteractive and verify the live Game View manually.");
        return false;
    }

    private static bool IsPng(string path)
    {
        if (!File.Exists(path)) return false;
        try
        {
            using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            if (file.Length < 24) return false;
            byte[] signature = { 137, 80, 78, 71, 13, 10, 26, 10 };
            foreach (byte b in signature)
                if (file.ReadByte() != b) return false;
            return true;
        }
        catch (IOException) { return false; }
    }

    private static void Finish(string failure)
    {
        if (finishing) return;
        finishing = true;
        SessionState.EraseBool(Running); SessionState.EraseString(Image); SessionState.EraseString(Mode);
        SessionState.EraseString(DashboardSnapshot);
        SessionState.EraseString(FrameMinutes); SessionState.EraseString(FrameOutput);
        SessionState.EraseString(FrameRecords); SessionState.EraseString(FrameFleet); SessionState.EraseInt(FrameCount);
        SessionState.EraseBool(Captured); SessionState.EraseFloat(Started);
        if (failure != null) Debug.LogError("Taxi policy smoke failed: " + failure);
        else Debug.Log("Taxi policy smoke completed.");
        EditorApplication.Exit(failure == null ? 0 : 1);
    }
}
