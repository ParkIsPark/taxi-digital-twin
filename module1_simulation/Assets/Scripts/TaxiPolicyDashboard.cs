using System;
using System.Collections.Generic;
using System.Globalization;
using UnityEngine;

// A view of simulation snapshots. This class does not advance or change the simulation.
internal sealed class TaxiPolicyDashboard
{
    private const int HistoryLimit = 512;
    private const float Width = 320f;
    private const float Height = 451f;
    private const float Padding = 14f;
    private const float InnerWidth = Width - 2 * Padding;
    private static readonly string[] PolicyNames = { "OFF", "POLICY 1", "POLICY 2", "POLICY 3" };

    private struct Sample
    {
        internal int Minute;
        internal int Unpicked;
        internal double MeanWait;
        internal double EmptyUnits;
        internal int Preset;
    }

    private readonly List<Sample> history = new List<Sample>(HistoryLimit);
    private int graphTab;
    private GUIStyle textStyle;
    private GUIStyle smallStyle;
    private GUIStyle boldStyle;
    private GUIStyle buttonStyle;
    private GUIStyle wrappedStyle;
    private Vector2 startupScroll;
    private string startupMessage;
    private Vector2 failureScroll;
    private string failureMessage;

    private static readonly Color Background = new Color(0.071f, 0.086f, 0.11f, 0.91f);
    private static readonly Color Border = new Color(0.165f, 0.192f, 0.231f, 1f);
    private static readonly Color Divider = new Color(0.137f, 0.165f, 0.2f, 1f);
    private static readonly Color Text = new Color(0.902f, 0.918f, 0.941f, 1f);
    private static readonly Color Muted = new Color(0.541f, 0.58f, 0.639f, 1f);
    private static readonly Color SwitchColor = new Color(1f, 0.561f, 0.847f, 0.8f);
    private static readonly Color[] PolicyColors =
    {
        new Color(0.42f, 0.455f, 0.502f, 1f),
        new Color(0.306f, 0.659f, 1f, 1f),
        new Color(0.69f, 0.486f, 1f, 1f),
        new Color(1f, 0.71f, 0.278f, 1f)
    };

    internal void AddSample(int minute, int unpicked, double meanWaitMinutes, double emptyUnits, int preset)
    {
        // A clock moving backwards indicates a new run, not a policy transition.
        if (history.Count > 0 && minute < history[history.Count - 1].Minute)
            history.Clear();

        if (history.Count == HistoryLimit)
            history.RemoveAt(0);
        history.Add(new Sample
        {
            Minute = minute,
            Unpicked = unpicked,
            MeanWait = meanWaitMinutes,
            EmptyUnits = emptyUnits,
            Preset = preset
        });
    }

    internal void Draw(float minute, int unpicked, int picked, double meanWaitMinutes,
        double emptyUnits, int preset, int? pendingPreset, bool interactive, bool finished, bool failed, Action<int> select,
        int nextTick, TaxiPolicyLoop experiment, int? lastConfirmedMinute, int? confirmingPreset, string failureDetail)
    {
        // Preserve caller state even when a callback or an IMGUI operation throws.
        Matrix4x4 oldMatrix = GUI.matrix;
        Color oldColor = GUI.color;
        Color oldBackground = GUI.backgroundColor;
        Color oldContent = GUI.contentColor;
        bool oldEnabled = GUI.enabled;
        try
        {
            EnsureStyles();
            bool isAuto = experiment != null && experiment.IsEditorAuto;
            bool hasApplied = !isAuto || lastConfirmedMinute.HasValue;
            bool hasSelection = pendingPreset.HasValue || confirmingPreset.HasValue;
            int selected = pendingPreset ?? confirmingPreset ?? preset;
            string selectedTitle = (hasSelection ? "Selected: " : lastConfirmedMinute.HasValue ? "Applied: " : "Default: ")
                + PolicyName(selected);
            string selectedParameters = ResolveParameters(selected, experiment);
            string appliedTitle = lastConfirmedMinute.HasValue
                ? "Applied: " + PolicyName(preset) + " @ " + FormatClock(lastConfirmedMinute.Value)
                : hasApplied ? "Applied: " + PolicyName(preset) : "Default: " + PolicyName(preset) + " · not yet applied";
            string appliedParameters = hasSelection && selected != preset && hasApplied
                ? ResolveParameters(preset, experiment) : string.Empty;
            string requestStatus = confirmingPreset.HasValue
                ? (failed ? "Unconfirmed: " : "Checking ") + PolicyName(confirmingPreset.Value)
                    + (failed ? "" : "...")
                : string.Empty;
            string timing = failed ? string.Empty : finished ? "Run finished" : nextTick > 0
                ? "Next boundary " + FormatClock(nextTick) + " · " + FormatNumber(Math.Max(0d, (double)nextTick - minute), "0.0") + " sim min"
                : "No future decision";
            string failure = !failed ? string.Empty : string.IsNullOrWhiteSpace(failureDetail)
                ? "Failure: no detail reported" : "Failure: " + failureDetail;
            if (failureMessage != failure)
            {
                failureMessage = failure;
                failureScroll = Vector2.zero;
            }

            bool showAppliedTitle = hasSelection || !lastConfirmedMinute.HasValue;
            if (!hasSelection && !lastConfirmedMinute.HasValue && isAuto)
            {
                selectedTitle += " · not yet applied";
                showAppliedTitle = false;
            }
            if (!hasSelection && lastConfirmedMinute.HasValue)
                selectedTitle = appliedTitle;

            string autoInfo = string.Empty;
            if (isAuto)
            {
                string session = Convert.ToString(experiment.SessionId, CultureInfo.InvariantCulture);
                session = string.IsNullOrEmpty(session) ? "--" : session.Substring(0, Math.Min(8, session.Length));
                string model = Convert.ToString(experiment.EditorModel, CultureInfo.InvariantCulture);
                autoInfo = "Auto demo · " + (string.IsNullOrEmpty(model) ? "model unavailable" : model) + " · ID " + session;
            }

            float selectedHeight = StatusHeight(selectedParameters);
            float appliedHeight = StatusHeight(appliedParameters);
            float autoHeight = StatusHeight(autoInfo);
            float failureHeight = Mathf.Min(42f, StatusHeight(failure));
            float detailEnd = 99f + selectedHeight + (showAppliedTitle ? 16f : 0f) + appliedHeight
                + (requestStatus.Length > 0 ? 16f : 0f) + (timing.Length > 0 ? 16f : 0f)
                + failureHeight + autoHeight;
            float offset = Mathf.Max(0f, detailEnd + 4f - 154f);
            BeginPanel(oldMatrix, Height + offset);
            Color policyColor = hasApplied ? GetPolicyColor(preset) : Muted;
            Fill(new Rect(Padding, 21, 7, 7), policyColor);
            Label(new Rect(27, 12, 113, 24), failed ? "STOPPED" : (finished ? "FINISHED" : "LIVE"), boldStyle, Text, TextAnchor.MiddleLeft);
            Label(new Rect(116, 12, 190, 24), "SIM MIN  " + FormatNumber(minute, "0.0"), smallStyle, Muted, TextAnchor.MiddleRight);
            Rule(41);

            GUI.enabled = oldEnabled && (interactive || confirmingPreset.HasValue) && !finished && !failed && select != null;
            for (int i = 0; i < PolicyNames.Length; i++)
            {
                Rect r = new Rect(Padding + i * 74f, 49, 70, 28);
                bool active = hasApplied && preset == i;
                bool pending = hasSelection && selected == i;
                Fill(r, active ? PolicyColors[i] : new Color(0.11f, 0.133f, 0.165f, 0.8f));
                Outline(r, pending ? SwitchColor : (active ? PolicyColors[i] : Border));
                if (pending)
                    Fill(new Rect(r.xMax - 8, r.y + 4, 4, 4), SwitchColor);
                buttonStyle.normal.textColor = active ? new Color(0.043f, 0.055f, 0.071f) : Muted;
                buttonStyle.hover.textColor = active ? buttonStyle.normal.textColor : PolicyColors[i];
                buttonStyle.active.textColor = buttonStyle.hover.textColor;
                if (GUI.Button(r, PolicyNames[i], buttonStyle))
                    select(i);
            }
            GUI.enabled = oldEnabled;

            Label(new Rect(Padding, 81, InnerWidth, 18), selectedTitle, textStyle, Text, TextAnchor.MiddleLeft);
            float y = 99f;
            DrawStatus(ref y, selectedParameters, selectedHeight, Muted);
            if (showAppliedTitle)
            {
                Label(new Rect(Padding, y, InnerWidth, 16), appliedTitle, smallStyle, Text, TextAnchor.MiddleLeft);
                y += 16f;
            }
            DrawStatus(ref y, appliedParameters, appliedHeight, Muted);
            if (requestStatus.Length > 0)
            {
                Label(new Rect(Padding, y, InnerWidth, 16), requestStatus, smallStyle, SwitchColor, TextAnchor.MiddleLeft);
                y += 16f;
            }
            if (timing.Length > 0)
            {
                Label(new Rect(Padding, y, InnerWidth, 16), timing, smallStyle, Muted, TextAnchor.MiddleLeft);
                y += 16f;
            }
            if (failureHeight > 0f)
            {
                if (StatusHeight(failure) > failureHeight)
                {
                    float textWidth = InnerWidth - 18f;
                    float scrollHeight = wrappedStyle.CalcHeight(new GUIContent(failure), textWidth);
                    failureScroll = GUI.BeginScrollView(new Rect(Padding, y, InnerWidth, failureHeight), failureScroll,
                        new Rect(0, 0, textWidth, scrollHeight));
                    try { Label(new Rect(0, 0, textWidth, scrollHeight), failure, wrappedStyle, SwitchColor, TextAnchor.UpperLeft); }
                    finally { GUI.EndScrollView(); }
                    y += failureHeight;
                }
                else
                {
                    DrawStatus(ref y, failure, failureHeight, SwitchColor);
                }
            }
            DrawStatus(ref y, autoInfo, autoHeight, Muted);
            Rule(154 + offset);

            MetricRow(158 + offset, "Open requests", unpicked.ToString(CultureInfo.InvariantCulture), "pending");
            MetricRow(180 + offset, "Avg observed wait", FormatNumber(meanWaitMinutes, "0.0"), "min");
            MetricRow(202 + offset, "Empty distance", FormatNumber(emptyUnits, "0.0"), "units");
            MetricRow(224 + offset, "Picked", picked.ToString(CultureInfo.InvariantCulture), "requests");
            Rule(247 + offset);

            string[] tabs = { "OPEN REQUESTS", "AVG WAIT", "EMPTY DIST." };
            float[] tabX = { 14f, 122f, 214f };
            float[] tabWidth = { 104f, 88f, 92f };
            for (int i = 0; i < tabs.Length; i++)
            {
                Rect r = new Rect(tabX[i], 251 + offset, tabWidth[i], 25);
                buttonStyle.normal.textColor = i == graphTab ? Text : Muted;
                buttonStyle.hover.textColor = Text;
                buttonStyle.active.textColor = Text;
                if (GUI.Button(r, tabs[i], buttonStyle))
                    graphTab = i;
                if (i == graphTab)
                    Fill(new Rect(r.x, r.yMax - 2, r.width, 2), policyColor);
            }

            GUI.enabled = oldEnabled;
            DrawGraph(offset);
            Label(new Rect(Padding, 427 + offset, 292, 16), "Pink dashes: sampled policy switches", smallStyle, Muted, TextAnchor.MiddleLeft);
        }
        finally
        {
            GUI.matrix = oldMatrix;
            GUI.color = oldColor;
            GUI.backgroundColor = oldBackground;
            GUI.contentColor = oldContent;
            GUI.enabled = oldEnabled;
        }
    }

    internal void DrawStartup(string message, bool failed)
    {
        Matrix4x4 oldMatrix = GUI.matrix;
        Color oldColor = GUI.color;
        Color oldBackground = GUI.backgroundColor;
        Color oldContent = GUI.contentColor;
        bool oldEnabled = GUI.enabled;
        try
        {
            EnsureStyles();
            string status = string.IsNullOrWhiteSpace(message)
                ? (failed ? "The taxi policy session could not start." : "Preparing the taxi policy session…")
                : message;
            if (startupMessage != status)
            {
                startupMessage = status;
                startupScroll = Vector2.zero;
            }
            var content = new GUIContent(status);
            const float bodyHeight = 34f;
            float messageHeight = wrappedStyle.CalcHeight(content, InnerWidth);
            BeginPanel(oldMatrix, Height);
            Color statusColor = failed ? SwitchColor : Muted;
            Fill(new Rect(Padding, 21, 7, 7), statusColor);
            Label(new Rect(27, 12, 170, 24), failed ? "STARTUP FAILED" : "STARTING TAXI POLICY", boldStyle, Text, TextAnchor.MiddleLeft);
            Label(new Rect(197, 12, 109, 24), "HOLD AT 07:00", smallStyle, Muted, TextAnchor.MiddleRight);
            Rule(41);

            // Draw the controls as labels until the live dashboard can accept a selection.
            for (int i = 0; i < PolicyNames.Length; i++)
            {
                Rect r = new Rect(Padding + i * 74f, 49, 70, 28);
                Fill(r, new Color(0.11f, 0.133f, 0.165f, 0.8f));
                Outline(r, Border);
                Label(r, PolicyNames[i], buttonStyle, Text, TextAnchor.MiddleCenter);
            }

            Label(new Rect(Padding, 81, InnerWidth, 18), failed ? "Python session unavailable" : "Waiting for Python to be ready", textStyle, Text, TextAnchor.MiddleLeft);
            if (messageHeight > bodyHeight)
            {
                float textWidth = InnerWidth - 18f;
                float scrollHeight = wrappedStyle.CalcHeight(content, textWidth);
                startupScroll = GUI.BeginScrollView(new Rect(Padding, 99, InnerWidth, bodyHeight), startupScroll,
                    new Rect(0, 0, textWidth, scrollHeight));
                try { Label(new Rect(0, 0, textWidth, scrollHeight), status, wrappedStyle, statusColor, TextAnchor.UpperLeft); }
                finally { GUI.EndScrollView(); }
            }
            else
            {
                Label(new Rect(Padding, 99, InnerWidth, bodyHeight), status, wrappedStyle, statusColor, TextAnchor.UpperLeft);
            }

            Label(new Rect(Padding, 135, InnerWidth, 16), failed
                ? "Stop Play mode, then press Play to retry."
                : "Policy controls unlock when Python is ready.", smallStyle, Muted, TextAnchor.MiddleLeft);
            Rule(154);

            const string placeholder = "\u2014";
            MetricRow(158, "Open requests", placeholder, "pending");
            MetricRow(180, "Avg observed wait", placeholder, "min");
            MetricRow(202, "Empty distance", placeholder, "units");
            MetricRow(224, "Picked", placeholder, "requests");
            Rule(247);

            Label(new Rect(14, 251, 104, 25), "OPEN REQUESTS", buttonStyle, Muted, TextAnchor.MiddleCenter);
            Label(new Rect(122, 251, 88, 25), "AVG WAIT", buttonStyle, Muted, TextAnchor.MiddleCenter);
            Label(new Rect(214, 251, 92, 25), "EMPTY DIST.", buttonStyle, Muted, TextAnchor.MiddleCenter);

            // Keep the live plot footprint without drawing any data from a prior run.
            Rect plot = new Rect(45, 302, 261, 103);
            Fill(plot, new Color(0.075f, 0.094f, 0.118f, 0.55f));
            Fill(new Rect(plot.x, plot.y + plot.height / 3f, plot.width, 1), Divider);
            Fill(new Rect(plot.x, plot.y + 2f * plot.height / 3f, plot.width, 1), Divider);
            Label(plot, "No samples yet", smallStyle, Muted, TextAnchor.MiddleCenter);
        }
        finally
        {
            GUI.matrix = oldMatrix;
            GUI.color = oldColor;
            GUI.backgroundColor = oldBackground;
            GUI.contentColor = oldContent;
            GUI.enabled = oldEnabled;
        }
    }

    private static void BeginPanel(Matrix4x4 oldMatrix, float height)
    {
        float scale = Mathf.Clamp(Mathf.Min((Screen.width - 16f) / Width, (Screen.height - 16f) / height), 0.01f, 1f);
        float x = Mathf.Max(0f, Screen.width - Width * scale - 16f);
        float y = Mathf.Min(16f, Mathf.Max(0f, Screen.height - height * scale));
        GUI.matrix = oldMatrix * Matrix4x4.TRS(new Vector3(x, y, 0f), Quaternion.identity, new Vector3(scale, scale, 1f));
        GUI.color = Color.white;
        GUI.backgroundColor = Color.white;
        GUI.contentColor = Color.white;
        Fill(new Rect(0, 0, Width, height), Background);
        Outline(new Rect(0, 0, Width, height), Border);
    }

    private float StatusHeight(string text)
    {
        return text.Length == 0 ? 0f : Mathf.Max(16f, wrappedStyle.CalcHeight(new GUIContent(text), InnerWidth));
    }

    private void DrawStatus(ref float y, string text, float height, Color color)
    {
        if (height <= 0f) return;
        Label(new Rect(Padding, y, InnerWidth, height), text, wrappedStyle, color, TextAnchor.UpperLeft);
        y += height;
    }

    private static string ResolveParameters(int selected, TaxiPolicyLoop experiment)
    {
        if (selected == 0) return "No reposition moves";
        if (selected < 0 || selected >= PolicyNames.Length) return "Parameters unavailable";

        bool isEditorAuto = experiment != null && experiment.IsEditorAuto;
        double step, cap;
        string parameters;
        if (isEditorAuto)
        {
            parameters = experiment.TryGetEditorParameters(selected, out step, out cap)
                ? "Step " + FormatNumber(step, "0.00##") + " · Cap " + FormatNumber(cap, "0.00##")
                : "Step / cap unavailable";
        }
        else
        {
            switch (selected)
            {
                case 1: parameters = "Legacy · Step 0.05 · Cap 1.25"; break;
                case 2: parameters = "Legacy · Step 0.10 · Cap 1.50"; break;
                default: parameters = "Legacy · Step 0.20 · Cap 1.80"; break;
            }
        }

        double? maxRepositionMinutes = experiment?.MaxRepositionMinutes;
        return parameters + " · Min net gap " + FormatNumber(TaxiDemandSimulation.MinimumShortage(selected), "0.00##")
            + (maxRepositionMinutes.HasValue
                ? " · Max reposition " + FormatNumber(maxRepositionMinutes.Value, "0.##") + " min"
                : " · ETA uncapped");
    }

    private static string PolicyName(int preset)
    {
        return preset >= 0 && preset < PolicyNames.Length ? PolicyNames[preset] : "Unknown policy";
    }

    private static string FormatClock(int minute)
    {
        int dayMinute = ((minute % 1440) + 1440) % 1440;
        return (dayMinute / 60).ToString("00", CultureInfo.InvariantCulture) + ":"
            + (dayMinute % 60).ToString("00", CultureInfo.InvariantCulture);
    }

    private void DrawGraph(float offset)
    {
        Rect plot = new Rect(45, 302 + offset, 261, 103);
        Fill(plot, new Color(0.075f, 0.094f, 0.118f, 0.55f));
        Fill(new Rect(plot.x, plot.y + plot.height / 3f, plot.width, 1), Divider);
        Fill(new Rect(plot.x, plot.y + 2f * plot.height / 3f, plot.width, 1), Divider);
        if (history.Count == 0)
        {
            Label(plot, "Waiting for samples", smallStyle, Muted, TextAnchor.MiddleCenter);
            return;
        }

        double max = 0;
        bool hasValue = false;
        for (int i = 0; i < history.Count; i++)
        {
            double v = SampleValue(history[i]);
            if (!IsFinite(v)) continue;
            max = Math.Max(max, Math.Max(0, v));
            hasValue = true;
        }
        if (!hasValue)
        {
            Label(plot, "No valid samples", smallStyle, Muted, TextAnchor.MiddleCenter);
            return;
        }
        // A zero baseline makes the axis meaningful, including constant histories.
        double axisMax = max > 0 ? max * 1.1 : 1;
        if (!IsFinite(axisMax)) axisMax = max;
        Label(new Rect(0, plot.y - 7, 41, 16), FormatNumber(axisMax, "0.#"), smallStyle, Muted, TextAnchor.MiddleRight);
        Label(new Rect(0, plot.yMax - 9, 41, 16), "0", smallStyle, Muted, TextAnchor.MiddleRight);

        int firstMinute = history[0].Minute;
        int lastMinute = history[history.Count - 1].Minute;
        double duration = (double)lastMinute - firstMinute;
        float lastLabelX = -1000f;
        for (int i = 1; i < history.Count; i++)
        {
            if (history[i].Preset == history[i - 1].Preset) continue;
            float sx = GraphX(history[i].Minute, firstMinute, duration, plot);
            for (float yy = plot.y; yy < plot.yMax; yy += 6f)
                Fill(new Rect(sx, yy, 1, Mathf.Min(3f, plot.yMax - yy)), SwitchColor);
            // Keep labels readable if several switches occurred close together.
            if (sx - lastLabelX >= 42f)
            {
                float labelX = Mathf.Clamp(sx + 2f, plot.x, plot.xMax - 40f);
                Label(new Rect(labelX, plot.y + 1, 40, 14), "m " + history[i].Minute.ToString(CultureInfo.InvariantCulture), smallStyle, SwitchColor, TextAnchor.MiddleLeft);
                lastLabelX = sx;
            }
        }

        for (int i = 1; i < history.Count; i++)
        {
            double a = SampleValue(history[i - 1]);
            double b = SampleValue(history[i]);
            if (!IsFinite(a) || !IsFinite(b)) continue;
            Vector2 p1 = new Vector2(GraphX(history[i - 1].Minute, firstMinute, duration, plot), GraphY(a, axisMax, plot));
            Vector2 p2 = new Vector2(GraphX(history[i].Minute, firstMinute, duration, plot), GraphY(b, axisMax, plot));
            Line(p1, p2, 2f, GetPolicyColor(history[i - 1].Preset));
        }
        Sample last = history[history.Count - 1];
        double lastValue = SampleValue(last);
        if (IsFinite(lastValue))
        {
            float px = GraphX(last.Minute, firstMinute, duration, plot);
            float py = GraphY(lastValue, axisMax, plot);
            Fill(new Rect(Mathf.Clamp(px - 3, plot.x, plot.xMax - 6), Mathf.Clamp(py - 3, plot.y, plot.yMax - 6), 6, 6), GetPolicyColor(last.Preset));
        }
        Label(new Rect(plot.x, plot.yMax + 2, 115, 16), "min " + firstMinute.ToString(CultureInfo.InvariantCulture), smallStyle, Muted, TextAnchor.MiddleLeft);
        Label(new Rect(plot.xMax - 115, plot.yMax + 2, 115, 16), "min " + lastMinute.ToString(CultureInfo.InvariantCulture), smallStyle, Muted, TextAnchor.MiddleRight);
    }

    private double SampleValue(Sample s)
    {
        if (graphTab == 0) return s.Unpicked;
        return graphTab == 1 ? s.MeanWait : s.EmptyUnits;
    }

    private static float GraphX(int minute, int firstMinute, double duration, Rect plot)
    {
        if (duration <= 0) return plot.xMax;
        return plot.x + (float)(((double)minute - firstMinute) / duration) * plot.width;
    }

    private static float GraphY(double value, double max, Rect plot)
    {
        return plot.yMax - (float)Math.Max(0, Math.Min(1, value / max)) * plot.height;
    }

    private void MetricRow(float y, string name, string value, string unit)
    {
        Label(new Rect(Padding, y, 146, 23), name, textStyle, Muted, TextAnchor.MiddleLeft);
        Label(new Rect(150, y, 92, 23), value, boldStyle, Text, TextAnchor.MiddleRight);
        Label(new Rect(248, y, 58, 23), unit, smallStyle, Muted, TextAnchor.MiddleRight);
    }

    private void EnsureStyles()
    {
        if (textStyle != null) return;
        textStyle = new GUIStyle(GUI.skin.label) { fontSize = 12, richText = false, wordWrap = false, padding = new RectOffset(0, 0, 0, 0) };
        smallStyle = new GUIStyle(textStyle) { fontSize = 10, clipping = TextClipping.Clip };
        wrappedStyle = new GUIStyle(textStyle) { wordWrap = true, alignment = TextAnchor.UpperLeft };
        boldStyle = new GUIStyle(textStyle) { fontSize = 14, fontStyle = FontStyle.Bold };
        buttonStyle = new GUIStyle(GUIStyle.none) { fontSize = 10, fontStyle = FontStyle.Bold, alignment = TextAnchor.MiddleCenter, wordWrap = false, padding = new RectOffset(0, 0, 0, 0) };
    }

    private static void Label(Rect rect, string text, GUIStyle style, Color color, TextAnchor alignment)
    {
        style.normal.textColor = color;
        style.alignment = alignment;
        GUI.Label(rect, text, style);
    }

    private static void Fill(Rect rect, Color color)
    {
        Color previous = GUI.color;
        GUI.color = color;
        GUI.DrawTexture(rect, Texture2D.whiteTexture);
        GUI.color = previous;
    }

    private static void Outline(Rect r, Color color)
    {
        Fill(new Rect(r.x, r.y, r.width, 1), color);
        Fill(new Rect(r.x, r.yMax - 1, r.width, 1), color);
        Fill(new Rect(r.x, r.y, 1, r.height), color);
        Fill(new Rect(r.xMax - 1, r.y, 1, r.height), color);
    }

    private static void Rule(float y)
    {
        Fill(new Rect(Padding, y, Width - 2 * Padding, 1), Divider);
    }

    private static void Line(Vector2 from, Vector2 to, float thickness, Color color)
    {
        Vector2 delta = to - from;
        float length = delta.magnitude;
        if (length < 0.01f) return;
        Matrix4x4 previous = GUI.matrix;
        try
        {
            float angle = Mathf.Atan2(delta.y, delta.x) * Mathf.Rad2Deg;
            GUI.matrix = previous * Matrix4x4.TRS(new Vector3(from.x, from.y, 0f), Quaternion.Euler(0f, 0f, angle), Vector3.one);
            Fill(new Rect(0, -thickness / 2, length, thickness), color);
        }
        finally { GUI.matrix = previous; }
    }

    private static Color GetPolicyColor(int preset)
    {
        return preset >= 0 && preset < PolicyColors.Length ? PolicyColors[preset] : Muted;
    }

    private static bool IsFinite(double value)
    {
        return !double.IsNaN(value) && !double.IsInfinity(value);
    }

    private static string FormatNumber(double value, string format)
    {
        return IsFinite(value) ? value.ToString(format, CultureInfo.InvariantCulture) : "--";
    }
}
