using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Net;
using System.Text;
using UnityEngine;

// Constructed for explicitly configured experiments or an Editor-owned service.
internal sealed class TaxiPolicyLoop
{
    [Serializable] internal sealed class RequestPoint
    {
        public string point_id;
        public int request_count, idle_taxis, inbound_taxis;
    }
    [Serializable] private class Request    {
        public string mode;
        public int decision_minute, policy_preset;
        public RequestPoint[] points;
    }
    [Serializable] private sealed class BucketRequest : Request
    {
        public bool forecast_buckets = true;
    }
    [Serializable] private sealed class EditorRequest : Request
    {
        public bool confirm_preset = true;
    }
    [Serializable] private sealed class SelectionManifest
    {
        public string session_id, observations_sha256, selected_model;
        public PolicyParameters[] policy_parameters;
    }
    [Serializable] private sealed class PolicyParameters
    {
        public int preset;
        public double step, cap;
    }
    [Serializable] internal sealed class ResponsePoint
    {
        public string point_id;
        public double predicted_demand_30m, gap, multiplier;
        public double[] predicted_calls_5m;
        public int idle_taxis;
    }
    [Serializable] private sealed class Response
    {
        public int decision_minute, policy_preset;
        public ResponsePoint[] points;
        public string session_id, observations_sha256;
    }

    internal readonly string Mode, DirectoryPath, ImagePath, CallsPath;
    internal readonly int InitialPreset;
    internal readonly DateTime SimDate;
    internal readonly double? MaxRepositionMinutes, MinutesPerSecond;
    internal readonly bool EtaDiagnostics;
    internal readonly bool Interactive, RemainingDemandFilter;
    internal string SessionId { get; private set; }
    internal string ObservationsSha256 { get; private set; }
    private readonly Uri endpoint;
    internal StreamWriter Reposition;
    internal StreamWriter DecisionTrace;
    private SelectionManifest editorSelection;
    internal bool IsEditorAuto => editorSelection != null;
    internal string EditorModel => editorSelection?.selected_model;

    internal bool TryGetEditorParameters(int preset, out double step, out double cap)
    {
        if (IsEditorAuto)
            foreach (PolicyParameters parameters in editorSelection.policy_parameters)
                if (parameters.preset == preset)
                {
                    step = parameters.step;
                    cap = parameters.cap;
                    return true;
                }
        step = cap = 0d;
        return false;
    }

    internal static TaxiPolicyLoop ForEditor(int port, string runDirectory)
    {
        if (port < 1 || port > 65535) throw new ArgumentOutOfRangeException(nameof(port), "Expected an owned service port from 1 to 65535.");
        if (string.IsNullOrWhiteSpace(runDirectory)) throw new ArgumentException("Expected the owned service run directory.", nameof(runDirectory));
        string directory = Path.GetFullPath(runDirectory);
        string path = Path.Combine(directory, "selection.json");
        SelectionManifest selection;
        try
        {
            selection = new ResponseValidator(File.ReadAllText(path), false, false).ReadSelection();
            if (!IsHex(selection.session_id, 32)) throw new InvalidDataException("session_id must be exactly 32 hex digits.");
            if (!IsHex(selection.observations_sha256, 64)) throw new InvalidDataException("observations_sha256 must be exactly 64 hex digits.");
            if (string.IsNullOrWhiteSpace(selection.selected_model)) throw new InvalidDataException("selected_model must be a nonempty string.");
            var presets = new HashSet<int>();
            foreach (PolicyParameters parameters in selection.policy_parameters ?? Array.Empty<PolicyParameters>())
            {
                if (parameters.preset < 1 || parameters.preset > 3 || !presets.Add(parameters.preset))
                    throw new InvalidDataException("policy_parameters must contain presets 1, 2 and 3 exactly once; invalid or repeated preset " + parameters.preset + ".");
                if (!Finite(parameters.step) || parameters.step <= 0)
                    throw new InvalidDataException("policy_parameters step must be finite and > 0 for preset " + parameters.preset + ".");
                if (!Finite(parameters.cap) || parameters.cap < 1)
                    throw new InvalidDataException("policy_parameters cap must be finite and >= 1 for preset " + parameters.preset + ".");
            }
            if (presets.Count != 3) throw new InvalidDataException("policy_parameters must contain presets 1, 2 and 3 exactly once.");
        }
        catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is InvalidDataException)
        {
            throw new InvalidDataException("Cannot use the owned service manifest at '" + path + "': " + ex.Message, ex);
        }
        var uri = new Uri("http://127.0.0.1:" + port.ToString(CultureInfo.InvariantCulture) + "/tick");
        return new TaxiPolicyLoop("policy", uri, Path.Combine(directory, "policy"), null, null, 3, true,
            new DateTime(2025, 1, 27), 30d, false, .23251647577353432, false)
        {
            editorSelection = selection,
            SessionId = selection.session_id,
            ObservationsSha256 = selection.observations_sha256
        };
    }

    internal static TaxiPolicyLoop FromArguments()
    {
        string[] args = Environment.GetCommandLineArgs();
        string mode = Option(args, "-taxiLoopMode");
        string calls = Option(args, "-taxiLoopCalls");
        string dateOption = Option(args, "-taxiLoopSimDate");
        string capOption = Option(args, "-taxiLoopMaxRepositionMinutes");
        string diagnosticsOption = Option(args, "-taxiLoopEtaDiagnostics");
        string rateOption = Option(args, "-taxiLoopMinutesPerSecond");
        string remainingOption = Option(args, "-taxiLoopRemainingDemandFilter");
        string traceOption = Option(args, "-taxiLoopDecisionTrace");
        bool remaining = false;
        if (remainingOption != null && !bool.TryParse(remainingOption, out remaining))
            throw new ArgumentException("Expected -taxiLoopRemainingDemandFilter true or false.");
        if (remaining && mode != "policy") throw new ArgumentException("Remaining demand requires policy mode.");
        if (mode == null)
        {
            if (calls != null || dateOption != null || capOption != null || diagnosticsOption != null || rateOption != null || traceOption != null)
                throw new ArgumentException("Taxi loop calls, date and ETA options require an experiment.");
            return null;
        }
        string url = Option(args, "-taxiLoopUrl");
        string directory = Option(args, "-taxiLoopOut");
        string image = Option(args, "-taxiLoopImage");
        string presetOption = Option(args, "-taxiLoopPreset");
        string interactiveOption = Option(args, "-taxiLoopInteractive");
        if (mode != "baseline" && mode != "policy") throw new ArgumentException("Invalid taxi loop mode.");
        int preset = mode == "baseline" ? 0 : 2;
        if (presetOption != null)
        {
            if (mode == "baseline") throw new ArgumentException("Baseline does not accept -taxiLoopPreset.");
            if (presetOption != "1" && presetOption != "2" && presetOption != "3")
                throw new ArgumentException("Expected -taxiLoopPreset 1, 2 or 3.");
            preset = presetOption[0] - '0';
        }
        bool interactive = false;
        if (interactiveOption != null && !bool.TryParse(interactiveOption, out interactive))
            throw new ArgumentException("Expected -taxiLoopInteractive true or false.");
        if (mode == "baseline" && interactive) throw new ArgumentException("Baseline cannot be interactive.");
        if (!Uri.TryCreate(url, UriKind.Absolute, out Uri uri) || uri.Scheme != "http" ||
            uri.Host != "127.0.0.1" || uri.Port <= 0 || uri.AbsolutePath != "/tick" ||
            uri.Query.Length != 0 || uri.Fragment.Length != 0 || uri.UserInfo.Length != 0)
            throw new ArgumentException("Expected a loopback http://127.0.0.1:<port>/tick endpoint.");
        if (directory == null || !Path.IsPathFullyQualified(directory)) throw new ArgumentException("Expected absolute mode directory.");
        if (image != null && (!Path.IsPathFullyQualified(image) || !string.Equals(Path.GetExtension(image), ".png", StringComparison.OrdinalIgnoreCase)))
            throw new ArgumentException("Expected absolute PNG evidence path.");
        if (calls != null && !Path.IsPathFullyQualified(calls)) throw new ArgumentException("Expected absolute taxi calls path.");
        string dateText = dateOption ?? "2025-01-27";
        if (!DateTime.TryParseExact(dateText, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out DateTime date) ||
            date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture) != dateText)
            throw new ArgumentException("Expected -taxiLoopSimDate YYYY-MM-DD.");
        double? cap = null;
        if (capOption != null)
        {
            if (!double.TryParse(capOption, NumberStyles.Float, CultureInfo.InvariantCulture, out double value) || !Finite(value) || value <= 0)
                throw new ArgumentException("Expected positive finite -taxiLoopMaxRepositionMinutes.");
            cap = value;
        }
        double? rate = null;
        if (rateOption != null)
        {
            if (!double.TryParse(rateOption, NumberStyles.Float, CultureInfo.InvariantCulture, out double value) || !Finite(value) || value <= 0)
                throw new ArgumentException("Expected positive finite -taxiLoopMinutesPerSecond.");
            rate = value;
        }
        bool diagnostics = false;
        if (diagnosticsOption != null && !bool.TryParse(diagnosticsOption, out diagnostics))
            throw new ArgumentException("Expected -taxiLoopEtaDiagnostics true or false.");
        if (remaining && (preset != 3 || interactive || cap != 30d))
            throw new ArgumentException("Remaining demand requires fixed P3 and an ETA cap of 30 minutes.");
        if (traceOption != null)
        {
            if (!Application.isBatchMode || mode != "policy" || interactive)
                throw new ArgumentException("Decision trace requires batch policy mode.");
            if (!Path.IsPathFullyQualified(traceOption) ||
                !string.Equals(Path.GetFileName(traceOption), "decision_trace.jsonl", StringComparison.Ordinal) ||
                !string.Equals(Path.GetFullPath(traceOption), Path.GetFullPath(Path.Combine(directory, "decision_trace.jsonl")), StringComparison.Ordinal))
                throw new ArgumentException("Decision trace must be decision_trace.jsonl in the mode directory.");
        }
        var loop = new TaxiPolicyLoop(mode, uri, Path.GetFullPath(directory), image == null ? null : Path.GetFullPath(image),
            calls == null ? null : Path.GetFullPath(calls), preset, interactive, date, cap, diagnostics, rate, remaining);
        if (traceOption != null)
        {
            try
            {
                loop.DecisionTrace = new StreamWriter(new FileStream(traceOption, FileMode.CreateNew, FileAccess.Write, FileShare.Read), new UTF8Encoding(false)) { AutoFlush = true, NewLine = "\n" };
            }
            catch { loop.Close(); throw; }
        }
        return loop;
    }

    private static string Option(string[] args, string flag)
    {
        string value = null;
        for (int i = 0; i < args.Length; i++)
            if (args[i] == flag)
            {
                if (value != null || i + 1 == args.Length || args[i + 1].StartsWith("-", StringComparison.Ordinal))
                    throw new ArgumentException("Invalid or duplicate " + flag);
                value = args[++i];
            }
        return value;
    }

    private TaxiPolicyLoop(string mode, Uri uri, string directory, string image, string calls, int initialPreset, bool interactive,
        DateTime simDate, double? maxRepositionMinutes, bool etaDiagnostics, double? minutesPerSecond, bool remainingDemandFilter)
    {
        RemainingDemandFilter = remainingDemandFilter;
        MinutesPerSecond = minutesPerSecond;
        SimDate = simDate; MaxRepositionMinutes = maxRepositionMinutes; EtaDiagnostics = etaDiagnostics;
        Mode = mode; endpoint = uri; DirectoryPath = directory; ImagePath = image; CallsPath = calls;
        InitialPreset = initialPreset; Interactive = interactive;
        System.IO.Directory.CreateDirectory(directory);
        Reposition = new StreamWriter(Path.Combine(directory, "reposition.csv")) { AutoFlush = true };
        Reposition.WriteLine("event,decision_minute,event_minute,taxi,origin,destination");
    }

    internal ResponsePoint[] Tick(int minute, RequestPoint[] points, int preset)
    {
        if (preset < 0 || preset > 3 || (Mode == "baseline" && preset != 0)) throw new ArgumentOutOfRangeException(nameof(preset));
        Request payload = IsEditorAuto ? (Request)new EditorRequest() : RemainingDemandFilter ? new BucketRequest() : new Request();
        payload.mode = Mode; payload.decision_minute = minute; payload.points = points; payload.policy_preset = preset;
        string json = JsonUtility.ToJson(payload);
        byte[] bytes = Encoding.UTF8.GetBytes(json);
        var request = (HttpWebRequest)WebRequest.Create(endpoint);
        request.Method = "POST"; request.ContentType = "application/json";
        request.Timeout = 5000; request.ReadWriteTimeout = 5000;
        request.AllowAutoRedirect = false; request.Proxy = null;
        request.ContentLength = bytes.Length;
        using (Stream output = request.GetRequestStream()) output.Write(bytes, 0, bytes.Length);
        string body;
        using (var response = (HttpWebResponse)request.GetResponse())
        {
            if (response.StatusCode != HttpStatusCode.OK) throw new InvalidDataException("Tick HTTP status is not 200.");
            using var reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8);
            body = reader.ReadToEnd();
        }
        // JsonUtility silently defaults missing fields and accepts some malformed numbers. Check the
        // JSON shape and all numeric tokens before deserializing it into writable public fields.
        new ResponseValidator(body, RemainingDemandFilter, IsEditorAuto).Validate();
        Response result = JsonUtility.FromJson<Response>(body);
        if (result == null || result.decision_minute != minute || result.points == null || result.points.Length != points.Length || points.Length != 9)
            throw new InvalidDataException("Tick response minute or point count mismatch.");
        if (IsEditorAuto && result.policy_preset != preset)
            throw new InvalidDataException("Tick response policy_preset mismatch: expected " + preset + ", received " + result.policy_preset + ".");
        var expected = new Dictionary<string, RequestPoint>(StringComparer.Ordinal);
        foreach (RequestPoint point in points) expected.Add(point.point_id, point);
        var seen = new HashSet<string>(StringComparer.Ordinal);
        foreach (ResponsePoint point in result.points)
        {
            if (point == null || point.point_id == null || !expected.TryGetValue(point.point_id, out RequestPoint input) ||
                !seen.Add(point.point_id) || point.idle_taxis != input.idle_taxis ||
                !Finite(point.predicted_demand_30m) || point.predicted_demand_30m < 0 ||
                !Finite(point.gap) || !Finite(point.multiplier) || point.multiplier < 0)
                throw new InvalidDataException("Invalid tick response point or supply.");
            if (RemainingDemandFilter)
            {
                var buckets = point.predicted_calls_5m;
                if (buckets == null || buckets.Length != 6)
                    throw new InvalidDataException("Expected six forecast buckets.");
                foreach (double value in buckets)
                    if (!Finite(value) || value < 0) throw new InvalidDataException("Invalid forecast bucket.");
            }
        }
        if (!IsEditorAuto && SessionId == null)
        {
            if (!IsHex(result.session_id, 32) || !IsHex(result.observations_sha256, 64))
                throw new InvalidDataException("Tick response requires a 32-hex session_id and a 64-hex observations_sha256.");
            SessionId = result.session_id;
            ObservationsSha256 = result.observations_sha256;
        }
        else if (!string.Equals(SessionId, result.session_id, StringComparison.Ordinal) ||
                 !string.Equals(ObservationsSha256, result.observations_sha256, StringComparison.Ordinal))
            throw new InvalidDataException(IsEditorAuto
                ? "Tick response session_id or observations_sha256 does not match the owned selection.json."
                : "Tick response session_id or observations_sha256 changed mid-run.");
        return result.points;
    }

    private static bool IsHex(string value, int length)
    {
        if (value == null || value.Length != length) return false;
        foreach (char c in value)
            if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f') && !(c >= 'A' && c <= 'F')) return false;
        return true;
    }

    private static bool Finite(double value) => !double.IsNaN(value) && !double.IsInfinity(value);
    internal void Close() { Reposition?.Dispose(); Reposition = null; DecisionTrace?.Dispose(); DecisionTrace = null; }

    // A deliberately small schema parser: requires each field exactly once and checks token
    // types and numeric syntax, with no trailing content.
    private sealed class ResponseValidator
    {
        private readonly string text; private int pos;
        private readonly bool forecastBuckets, confirmPreset;
        internal ResponseValidator(string text, bool forecastBuckets, bool confirmPreset)
        {
            this.text = text; this.forecastBuckets = forecastBuckets; this.confirmPreset = confirmPreset;
        }
        private void White() { while (pos < text.Length && (text[pos] == ' ' || text[pos] == '\n' || text[pos] == '\r' || text[pos] == '\t')) pos++; }
        private bool Take(char c) { White(); if (pos < text.Length && text[pos] == c) { pos++; return true; } return false; }
        private void Need(char c) { if (!Take(c)) throw new InvalidDataException("Invalid tick JSON."); }
        private string String()
        {
            Need('"'); var value = new StringBuilder();
            while (pos < text.Length)
            {
                char c = text[pos++];
                if (c == '"') return value.ToString();
                if (c < 32) throw new InvalidDataException("Invalid JSON string.");
                if (c == '\\')
                {
                    if (pos == text.Length) throw new InvalidDataException("Invalid JSON escape.");
                    c = text[pos++];
                    if (c == 'u')
                    {
                        if (pos + 4 > text.Length || !ushort.TryParse(text.Substring(pos, 4), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out ushort code)) throw new InvalidDataException("Invalid JSON escape.");
                        value.Append((char)code); pos += 4; continue;
                    }
                    switch (c) { case '"': case '\\': case '/': break; case 'b': c = '\b'; break; case 'f': c = '\f'; break; case 'n': c = '\n'; break; case 'r': c = '\r'; break; case 't': c = '\t'; break; default: throw new InvalidDataException("Invalid JSON escape."); }
                }
                value.Append(c);
            }
            throw new InvalidDataException("Unterminated JSON string.");
        }
        private double Number(bool integer)
        {
            White(); int start = pos;
            if (pos < text.Length && text[pos] == '-') pos++;
            if (pos == text.Length) throw new InvalidDataException("Missing JSON number.");
            if (text[pos] == '0') pos++;
            else { if (text[pos] < '1' || text[pos] > '9') throw new InvalidDataException("Invalid JSON number."); while (pos < text.Length && text[pos] >= '0' && text[pos] <= '9') pos++; }
            if (pos < text.Length && text[pos] == '.') { pos++; int digits = pos; while (pos < text.Length && text[pos] >= '0' && text[pos] <= '9') pos++; if (digits == pos || integer) throw new InvalidDataException("Invalid JSON number."); }
            if (pos < text.Length && (text[pos] == 'e' || text[pos] == 'E')) { pos++; if (pos < text.Length && (text[pos] == '+' || text[pos] == '-')) pos++; int digits = pos; while (pos < text.Length && text[pos] >= '0' && text[pos] <= '9') pos++; if (digits == pos || integer) throw new InvalidDataException("Invalid JSON number."); }
            string token = text.Substring(start, pos - start);
            if (!double.TryParse(token, NumberStyles.Float, CultureInfo.InvariantCulture, out double n) || !Finite(n) || (integer && !int.TryParse(token, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out _))) throw new InvalidDataException("Out of range JSON number.");
            return n;
        }

        // Parse the manifest's required fields without JsonUtility's numeric coercion or defaults.
        // Other selection metadata is allowed, but must still be valid JSON.
        internal SelectionManifest ReadSelection()
        {
            var selection = new SelectionManifest();
            ReadSelectionObject(key =>
            {
                switch (key)
                {
                    case "session_id": selection.session_id = String(); break;
                    case "observations_sha256": selection.observations_sha256 = String(); break;
                    case "selected_model": selection.selected_model = String(); break;
                    case "policy_parameters":
                        var parameters = new List<PolicyParameters>();
                        Need('[');
                        if (!Take(']'))
                        {
                            do
                            {
                                if (parameters.Count == 3) throw new InvalidDataException("Expected exactly three policy parameter entries.");
                                var entry = new PolicyParameters();
                                ReadSelectionObject(field =>
                                {
                                    switch (field)
                                    {
                                        case "preset": entry.preset = (int)Number(true); break;
                                        case "step": entry.step = Number(false); break;
                                        case "cap": entry.cap = Number(false); break;
                                        default: SkipSelectionValue(0); break;
                                    }
                                });
                                parameters.Add(entry);
                            } while (Take(','));
                            Need(']');
                        }
                        selection.policy_parameters = parameters.ToArray();
                        break;
                    default: SkipSelectionValue(0); break;
                }
            });
            White();
            if (pos != text.Length) throw new InvalidDataException("Trailing JSON in selection manifest.");
            return selection;
        }

        private void ReadSelectionObject(Action<string> readField)
        {
            Need('{');
            if (Take('}')) return;
            var fields = new HashSet<string>(StringComparer.Ordinal);
            do
            {
                string key = String();
                if (!fields.Add(key)) throw new InvalidDataException("Duplicate field '" + key + "'.");
                try { Need(':'); readField(key); }
                catch (InvalidDataException ex) { throw new InvalidDataException("Invalid '" + key + "': " + ex.Message, ex); }
            } while (Take(','));
            Need('}');
        }

        private void SkipSelectionValue(int depth)
        {
            if (depth == 64) throw new InvalidDataException("Selection metadata is nested too deeply.");
            White();
            if (pos == text.Length) throw new InvalidDataException("Missing selection metadata value.");
            switch (text[pos])
            {
                case '{': ReadSelectionObject(_ => SkipSelectionValue(depth + 1)); break;
                case '[':
                    Need('[');
                    if (Take(']')) break;
                    do { SkipSelectionValue(depth + 1); } while (Take(','));
                    Need(']');
                    break;
                case '"': String(); break;
                case 't': SelectionLiteral("true"); break;
                case 'f': SelectionLiteral("false"); break;
                case 'n': SelectionLiteral("null"); break;
                default: Number(false); break;
            }
        }

        private void SelectionLiteral(string literal)
        {
            if (text.Length - pos < literal.Length || string.CompareOrdinal(text, pos, literal, 0, literal.Length) != 0)
                throw new InvalidDataException("Invalid selection metadata value.");
            pos += literal.Length;
        }
        private void Object(bool point)
        {
            Need('{'); var fields = new HashSet<string>(StringComparer.Ordinal); int count = 0;
            do
            {
                string key = String(); if (!fields.Add(key)) throw new InvalidDataException("Duplicate JSON field."); Need(':'); count++;
                if (!point && key == "decision_minute") Number(true);
                else if (!point && confirmPreset && key == "policy_preset") Number(true);
                else if (!point && key == "points") Array();
                else if (!point && (key == "session_id" || key == "observations_sha256")) String();
                else if (point && key == "point_id") String();
                else if (point && key == "idle_taxis") Number(true);
                else if (point && (key == "predicted_demand_30m" || key == "gap" || key == "multiplier")) Number(false);
                else if (point && forecastBuckets && key == "predicted_calls_5m") Buckets();
                else throw new InvalidDataException("Unexpected tick JSON field.");
            } while (Take(','));
            Need('}'); if (count != (point ? (forecastBuckets ? 6 : 5) : (confirmPreset ? 5 : 4))) throw new InvalidDataException("Missing tick JSON field.");
        }
        private void Buckets()
        {
            Need('[');
            for (int i = 0; i < 6; i++)
            {
                if (i != 0) Need(',');
                Number(false);
            }
            Need(']');
        }
        private void Array() { Need('['); int count = 0; if (!Take(']')) { do { Object(true); count++; } while (Take(',')); Need(']'); } if (count != 9) throw new InvalidDataException("Expected nine points."); }
        internal void Validate() { Object(false); White(); if (pos != text.Length) throw new InvalidDataException("Trailing tick JSON."); }
    }
}
