#if UNITY_EDITOR
using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEngine;

// The simulation owns this host for one Play session and owns the loop returned by Poll.
// All lifecycle methods run on the Editor thread. Pipe callbacks only update child-local buffers.
internal sealed class TaxiPolicyServiceHost : IDisposable
{
    private const double StartupSeconds = 60;
    private const double ResolverSeconds = 8;
    private readonly Stopwatch elapsed = Stopwatch.StartNew();
    private string projectRoot, runDirectory, scriptPath, observationsPath;
    private string phase = "locating Python";
    private Child child;
    private TaxiPolicyLoop loop;
    private InvalidOperationException failure;
    private double resolverDeadline;
    private double? startupExitSeen, emptyPortSeen;
    private bool resolving, disposed;

    internal TaxiPolicyServiceHost()
    {
        if (Application.isBatchMode || !EditorApplication.isPlaying)
            throw new InvalidOperationException("The taxi policy service host requires an interactive Unity Editor Play session.");

        AssemblyReloadEvents.beforeAssemblyReload += Dispose;
        EditorApplication.playModeStateChanged += OnPlayModeStateChanged;
        try
        {
            projectRoot = Path.GetFullPath(Path.Combine(Application.dataPath, "..", ".."));
            string generation = DateTime.UtcNow.ToString("yyyyMMdd'T'HHmmssfff'Z'", CultureInfo.InvariantCulture)
                + "-" + Guid.NewGuid().ToString("N");
            runDirectory = Path.Combine(projectRoot, "output", "editor_play", generation);
            Directory.CreateDirectory(runDirectory);

            scriptPath = Path.Combine(projectRoot, "scripts", "taxi_policy_service.py");
            observationsPath = Path.Combine(projectRoot, "module2_preprocessing", "module2_output", "observed_features.csv");
            RequireFile(scriptPath, "Policy service script");
            RequireFile(observationsPath, "Tracked observations CSV");

            string python = Environment.GetEnvironmentVariable("TAXI_POLICY_PYTHON");
            if (!string.IsNullOrEmpty(python))
            {
                if (!Path.IsPathFullyQualified(python))
                    throw new ArgumentException("TAXI_POLICY_PYTHON must be the absolute path to a Python executable.");
                RequireFile(python, "TAXI_POLICY_PYTHON executable");
                StartService(python);
            }
            else
            {
                bool windows = Application.platform == RuntimePlatform.WindowsEditor;
                string venv = windows
                    ? Path.Combine(projectRoot, ".venv", "Scripts", "python.exe")
                    : Path.Combine(projectRoot, ".venv", "bin", "python");
                if (File.Exists(venv))
                    StartService(venv);
                else if (windows)
                {
                    // Resolve with the Windows launcher, but run the long-lived service directly.
                    // Write UTF-8 explicitly: the launcher's interpreter may have a different code page.
                    phase = "resolving Python with py -3";
                    resolving = true;
                    resolverDeadline = Math.Min(StartupSeconds, elapsed.Elapsed.TotalSeconds + ResolverSeconds);
                    StartChild("py.exe", true, false, "-3", "-I", "-S", "-c",
                        "import sys; sys.stdout.buffer.write(sys.executable.encode('utf-8') + b'\\n')");
                }
                else
                    StartService("python3");
            }
        }
        catch (Exception ex)
        {
            RecordFailure("Could not start the taxi policy service (" + phase + ").", ex);
        }
    }

    internal string StatusText
    {
        get
        {
            if (failure != null) return failure.Message;
            if (disposed) return "Taxi policy service stopped.";
            if (loop != null) return "Taxi policy service ready.";
            return string.Format(CultureInfo.InvariantCulture, "Starting taxi policy service: {0} ({1:F1}/{2:F0} s).",
                phase, elapsed.Elapsed.TotalSeconds, StartupSeconds);
        }
    }

    internal TaxiPolicyLoop Poll()
    {
        if (disposed) return null;
        if (failure != null) throw failure;
        if (loop != null) return loop;

        try
        {
            double now = elapsed.Elapsed.TotalSeconds;
            if (now >= StartupSeconds)
                throw new TimeoutException("Startup exceeded 60 seconds while " + phase + ".");

            bool exited = child.Process.HasExited;
            if (resolving)
            {
                if (now >= resolverDeadline)
                    throw new TimeoutException("The Windows Python launcher did not resolve an interpreter in time.");
                if (!exited) return null;
                int exitCode = child.Process.ExitCode;
                if (exitCode != 0)
                {
                    if (DrainingStartupStderr(now)) return null;
                    throw new InvalidOperationException("The Windows Python launcher exited with code " + ExitCodeText(exitCode) + ".");
                }
                if (!child.TryGetResolvedPath(out string python)) return null;
                if (string.IsNullOrEmpty(python) || !Path.IsPathFullyQualified(python))
                    throw new InvalidDataException("The Windows Python launcher did not return an absolute executable path.");
                RequireFile(python, "Resolved Python executable");
                string cleanupProblem = ReleaseChild();
                if (cleanupProblem != null) throw new InvalidOperationException(cleanupProblem);
                resolving = false;
                StartService(python);
                return null;
            }

            if (exited)
            {
                if (DrainingStartupStderr(now)) return null;
                throw new InvalidOperationException("Python exited before the policy service was ready (exit code "
                    + ExitCodeText(child.Process.ExitCode) + ").");
            }

            string portPath = Path.Combine(runDirectory, "port.txt");
            string portText = ReadPortFile(portPath);
            if (portText == null) return null;
            portText = portText.Trim();
            // A writer that creates the marker before writing it can briefly expose an empty file.
            if (portText.Length == 0)
            {
                if (!emptyPortSeen.HasValue) emptyPortSeen = now;
                if (now - emptyPortSeen.Value < 0.25) return null;
            }
            if (!int.TryParse(portText, NumberStyles.None, CultureInfo.InvariantCulture, out int port) || port < 1 || port > 65535)
                throw new InvalidDataException("Invalid port.txt: expected one TCP port between 1 and 65535.");

            // The factory validates the service selection manifest and constructs the loop on the main thread.
            if (elapsed.Elapsed.TotalSeconds >= StartupSeconds)
                throw new TimeoutException("Startup exceeded 60 seconds before connecting to the policy service.");
            loop = TaxiPolicyLoop.ForEditor(port, runDirectory);
            return loop;
        }
        catch (Exception ex)
        {
            throw RecordFailure("Taxi policy service startup failed.", ex);
        }
    }

    internal void CheckRunning()
    {
        if (disposed) return;
        if (failure != null) throw failure;
        if (loop == null) return;
        try
        {
            if (child.Process.HasExited)
                throw new InvalidOperationException("Python exited during Play (exit code "
                    + ExitCodeText(child.Process.ExitCode) + ").");
        }
        catch (Exception ex)
        {
            throw RecordFailure("Taxi policy service is no longer running.", ex);
        }
    }

    private bool DrainingStartupStderr(double now)
    {
        if (!startupExitSeen.HasValue) startupExitSeen = now;
        // Give the last asynchronous stderr callbacks time to arrive, without waiting on a pipe.
        return !child.StderrClosed && now - startupExitSeen.Value < 0.15;
    }

    private void StartService(string python)
    {
        phase = "waiting for Python to publish port.txt";
        StartChild(python, false, true, scriptPath, "--editor-autoconnect", "--editor-owner-stdin",
            "--observations", observationsPath, "--sim-date", "2025-01-27", "--output-dir", runDirectory);
    }

    private void StartChild(string executable, bool captureStdout, bool ownerStdin, params string[] arguments)
    {
        var commandLine = new StringBuilder();
        foreach (string argument in arguments)
        {
            if (commandLine.Length != 0) commandLine.Append(' ');
            AppendQuotedArgument(commandLine, argument);
        }

        var info = new ProcessStartInfo
        {
            FileName = executable,
            Arguments = commandLine.ToString(),
            WorkingDirectory = projectRoot,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = ownerStdin,
            RedirectStandardOutput = captureStdout,
            RedirectStandardError = true,
            StandardErrorEncoding = Encoding.UTF8
        };
        if (captureStdout) info.StandardOutputEncoding = Encoding.UTF8;
        info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        startupExitSeen = null;
        // Keep ownership even if starting asynchronous capture fails after Process.Start succeeds.
        child = new Child(info, captureStdout);
        try { child.Start(); }
        catch (Exception ex)
        {
            throw new InvalidOperationException("Could not launch '" + executable + "': " + ex.Message, ex);
        }
    }

    private static void AppendQuotedArgument(StringBuilder result, string value)
    {
        if (value.Length != 0 && value.IndexOf(' ') < 0 && value.IndexOf('\t') < 0 && value.IndexOf('"') < 0)
        {
            result.Append(value);
            return;
        }

        // CRT argv quoting: double backslashes before literal quotes and before the closing quote.
        result.Append('"');
        int slashes = 0;
        foreach (char c in value)
        {
            if (c == '\\') { ++slashes; continue; }
            result.Append('\\', c == '"' ? slashes * 2 + 1 : slashes);
            result.Append(c);
            slashes = 0;
        }
        result.Append('\\', slashes * 2);
        result.Append('"');
    }

    private static string ReadPortFile(string path)
    {
        try
        {
            using (var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            {
                var bytes = new byte[65];
                int length = 0;
                while (length < bytes.Length)
                {
                    int count = file.Read(bytes, length, bytes.Length - length);
                    if (count == 0) break;
                    length += count;
                }
                if (length == bytes.Length) throw new InvalidDataException("port.txt is too large.");
                return Encoding.UTF8.GetString(bytes, 0, length);
            }
        }
        catch (FileNotFoundException) { return null; }
    }

    private static void RequireFile(string path, string description)
    {
        if (!File.Exists(path)) throw new FileNotFoundException(description + " not found: " + path, path);
    }

    private static string ExitCodeText(int exitCode) => exitCode.ToString(CultureInfo.InvariantCulture);

    private InvalidOperationException RecordFailure(string message, Exception cause)
    {
        Child owned = child;
        string cleanupProblem = ReleaseChild();
        string stderr = owned?.StderrTail;
        var diagnostic = new StringBuilder(message).Append(' ').AppendLine(cause.Message)
            .AppendLine("Stop Play, fix the reported issue, then press Play again. If Python is missing or misconfigured, set TAXI_POLICY_PYTHON to the absolute path of a Python executable with the project dependencies installed.");
        if (runDirectory != null) diagnostic.AppendLine("Run directory: " + runDirectory);
        if (cleanupProblem != null) diagnostic.AppendLine(cleanupProblem);
        if (!string.IsNullOrWhiteSpace(stderr)) diagnostic.AppendLine("Python stderr (tail):").AppendLine(stderr.TrimEnd());
        string text = diagnostic.ToString().TrimEnd();
        if (runDirectory != null)
        {
            string path = Path.Combine(runDirectory, "host-error.txt");
            try
            {
                File.WriteAllText(path, text + Environment.NewLine + cause, Encoding.UTF8);
                text += Environment.NewLine + "Diagnostics: " + path;
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            catch (System.Security.SecurityException) { }
        }
        failure = new InvalidOperationException(text, cause);
        return failure;
    }

    private void OnPlayModeStateChanged(PlayModeStateChange state)
    {
        if (state == PlayModeStateChange.ExitingPlayMode) Dispose();
    }

    public void Dispose()
    {
        if (disposed) return;
        disposed = true;
        AssemblyReloadEvents.beforeAssemblyReload -= Dispose;
        EditorApplication.playModeStateChanged -= OnPlayModeStateChanged;
        loop = null;
        string cleanupProblem = ReleaseChild();
        if (cleanupProblem != null)
            UnityEngine.Debug.LogWarning(cleanupProblem + " Run directory: " + runDirectory);
    }

    private string ReleaseChild()
    {
        Child owned = child;
        child = null;
        return owned?.Stop();
    }

    private sealed class Child
    {
        private const int TailLimit = 8192;
        private const int PathLimit = 32768;
        private const int StopWaitMilliseconds = 300;
        private readonly object gate = new object();
        private readonly StringBuilder stderr = new StringBuilder();
        private readonly bool captureStdout;
        private bool started, stderrClosed, stdoutClosed;
        private string resolvedPath;
        internal Process Process { get; }

        internal Child(ProcessStartInfo info, bool captureStdout)
        {
            this.captureStdout = captureStdout;
            Process = new Process { StartInfo = info };
            Process.ErrorDataReceived += OnErrorData;
            if (captureStdout) Process.OutputDataReceived += OnOutputData;
        }

        internal void Start()
        {
            started = Process.Start();
            if (!started) throw new InvalidOperationException("Process.Start did not create a child process.");
            Process.BeginErrorReadLine();
            if (captureStdout) Process.BeginOutputReadLine();
        }

        internal bool StderrClosed { get { lock (gate) return stderrClosed; } }
        internal string StderrTail { get { lock (gate) return stderr.ToString(); } }

        internal bool TryGetResolvedPath(out string path)
        {
            lock (gate)
            {
                path = resolvedPath;
                return stdoutClosed;
            }
        }

        private void OnErrorData(object sender, DataReceivedEventArgs args)
        {
            lock (gate)
            {
                string line = args.Data;
                if (line == null) { stderrClosed = true; return; }
                int count = Math.Min(line.Length, TailLimit - 1);
                int excess = stderr.Length + count + 1 - TailLimit;
                if (excess > 0) stderr.Remove(0, excess);
                stderr.Append(line, line.Length - count, count).Append('\n');
            }
        }

        private void OnOutputData(object sender, DataReceivedEventArgs args)
        {
            lock (gate)
            {
                if (args.Data == null) stdoutClosed = true;
                else if (resolvedPath == null) resolvedPath = args.Data.Length <= PathLimit ? args.Data : string.Empty;
            }
        }

        internal string Stop()
        {
            string problem = null;
            bool ownerPipeClosed = false;
            if (started && Process.StartInfo.RedirectStandardInput)
            {
                try
                {
                    // Close before killing: EOF can reach Python through a venv launcher.
                    Process.StandardInput.Close();
                    ownerPipeClosed = true;
                }
                catch (Exception ex)
                {
                    problem = "Could not close the owned Python stdin pipe: " + ex.Message;
                }
            }
            try
            {
                if (started && !(ownerPipeClosed && Process.WaitForExit(StopWaitMilliseconds)) && !Process.HasExited)
                {
                    // Only signal the Process we started. It may exit between HasExited and Kill.
                    Process.Kill();
                    if (!Process.WaitForExit(StopWaitMilliseconds))
                        problem = (problem == null ? "" : problem + " ") + "The owned Python process did not exit after termination.";
                }
            }
            catch (Exception ex)
            {
                bool exited = false;
                try { exited = Process.HasExited; } catch (InvalidOperationException) { }
                catch (System.ComponentModel.Win32Exception) { }
                if (!exited) problem = (problem == null ? "" : problem + " ") + "Could not stop the owned Python process: " + ex.Message;
            }
            finally
            {
                Process.ErrorDataReceived -= OnErrorData;
                if (captureStdout) Process.OutputDataReceived -= OnOutputData;
                try { Process.Dispose(); }
                catch (Exception ex)
                {
                    problem = (problem == null ? "" : problem + " ") + "Could not release the owned process: " + ex.Message;
                }
            }
            return problem;
        }
    }
}
#endif
