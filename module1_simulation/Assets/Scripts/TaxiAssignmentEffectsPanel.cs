using System.Globalization;
using UnityEngine;

// Passive, read-only effects band. Draws only on Repaint, never consumes input,
// never writes to the snapshot. TaxiAssignmentEffectsSnapshot is supplied by the dashboard.
internal sealed class TaxiAssignmentEffectsPanel
{
    private const float LeftReserved = 336f, RightReserved = 352f, Top = 16f, Pad = 10f;
    private const float WideMin = 780f, WideMax = 1080f, WideHeight = 178f, BlockHeight = 134f;
    // The left HUD occupies the top-left corner through y=129; the docked fallback must start below it.
    private const float LeftHudBottom = 130f, DockMargin = 8f;
    private const string Dash = "\u2014", Dot = " \u00b7 ";

    private static readonly Color Bg = new Color(0.06f, 0.08f, 0.11f, 0.90f);
    private static readonly Color CellBg = new Color(1f, 1f, 1f, 0.08f);
    private static readonly Color Rule = new Color(1f, 1f, 1f, 0.18f);
    private static readonly Color Ink = new Color(0.96f, 0.97f, 0.98f, 1f);
    private static readonly Color Muted = new Color(0.68f, 0.73f, 0.78f, 1f);
    private static readonly Color Amber = new Color(1f, 0.74f, 0.25f, 1f);
    private static readonly Color Warn = new Color(1f, 0.50f, 0.42f, 1f);

    private GUIStyle small, mid, bold, big, num, wrap;

    internal void Draw(TaxiAssignmentEffectsSnapshot sample, bool failed)
    {
        if (Event.current == null || Event.current.type != EventType.Repaint) return;
        EnsureStyles();
        Color oldColor = GUI.color;
        try
        {
            int idle = 0, started = 0, arrived = 0;
            if (sample != null && sample.Zones != null)
            {
                for (int i = 0; i < sample.Zones.Length; i++)
                {
                    var z = sample.Zones[i];
                    idle += z.Idle; started += z.Started; arrived += z.Arrived;
                }
            }
            Color noteColor = failed ? Warn : Muted;
            float avail = Screen.width - LeftReserved - RightReserved;

            if (avail >= WideMin)
            {
                // The longer hint only when it cannot be pushed out by the STALE prefix.
                string note = Footer(sample, failed, !failed);
                float w = Mathf.Min(avail, WideMax);
                float x = LeftReserved + (avail - w) * 0.5f;
                float lw = Mathf.Floor(w * 0.34f), cw = Mathf.Floor(w * 0.24f), rw = w - lw - cw;
                Box(new Rect(x, Top, w, WideHeight), Bg);
                Box(new Rect(x + lw, Top + Pad, 1f, BlockHeight), Rule);
                Box(new Rect(x + lw + cw, Top + Pad, 1f, BlockHeight), Rule);
                Moves(new Rect(x + Pad, Top + Pad, lw - 2f * Pad, BlockHeight), sample, started, arrived, true);
                Wait(new Rect(x + lw + Pad, Top + Pad, cw - 2f * Pad, BlockHeight), sample);
                Grid(new Rect(x + lw + cw + Pad, Top + Pad, rw - 2f * Pad, BlockHeight), sample, idle);
                float fy = Top + Pad + BlockHeight + 4f;
                Box(new Rect(x + Pad, fy - 2f, w - 2f * Pad, 1f), Rule);
                L(x + Pad, fy, w - 2f * Pad, 24f, note, small, noteColor);
            }
            else
            {
                // Narrow reflow: stack all three indicators at full type size.
                // If the gap between the HUDs is too small, dock bottom-left, below the left HUD.
                string note = Footer(sample, failed, false);
                const float movesH = 76f, waitH = 102f;
                float gap = 6f, noteH = 62f;
                bool fits = avail >= 300f;
                float w = fits ? Mathf.Min(avail, 460f) : Mathf.Max(200f, Mathf.Min(Screen.width - 32f, 420f));
                float x = fits ? LeftReserved + (avail - w) * 0.5f : 16f;
                float iw = w - 2f * Pad;
                float y = Top;
                if (!fits)
                {
                    // Size the note to its text so the stack fits under the left HUD on short screens.
                    float minY = LeftHudBottom + DockMargin;
                    noteH = Mathf.Clamp(Mathf.Ceil(wrap.CalcHeight(new GUIContent(note), iw)) + 2f, 22f, 62f);
                    float body = Pad * 2f + movesH + waitH + BlockHeight + noteH;
                    if (minY + body + gap * 3f > Screen.height - DockMargin) gap = 2f;
                    y = Mathf.Max(minY, Screen.height - (body + gap * 3f) - 16f);
                }
                float h = Pad * 2f + movesH + waitH + BlockHeight + noteH + gap * 3f;
                Box(new Rect(x, y, w, h), Bg);
                float cy = y + Pad;
                Moves(new Rect(x + Pad, cy, iw, movesH), sample, started, arrived, false);
                cy += movesH + gap;
                Box(new Rect(x + Pad, cy - gap * 0.5f, iw, 1f), Rule);
                Wait(new Rect(x + Pad, cy, iw, waitH), sample);
                cy += waitH + gap;
                Box(new Rect(x + Pad, cy - gap * 0.5f, iw, 1f), Rule);
                Grid(new Rect(x + Pad, cy, iw, BlockHeight), sample, idle);
                cy += BlockHeight + gap;
                Box(new Rect(x + Pad, cy - gap * 0.5f, iw, 1f), Rule);
                L(x + Pad, cy, iw, noteH, note, wrap, noteColor);
            }
        }
        finally
        {
            GUI.color = oldColor;
        }
    }

    private void Moves(Rect r, TaxiAssignmentEffectsSnapshot s, int started, int arrived, bool showTargets)
    {
        L(r.x, r.y, r.width, 20f, "MOVES TO SHORTAGE", small, Muted);
        if (s == null)
        {
            L(r.x, r.y + 22f, r.width, 28f, Dash, bold, Muted);
            L(r.x, r.y + 50f, r.width, 24f, "Loading...", mid, Muted);
            return;
        }
        if (started == 0 && s.Relocating == 0)
        {
            L(r.x, r.y + 22f, r.width, 28f, Dash + " (0 sent)", bold, Muted);
            L(r.x, r.y + 50f, r.width, 24f, "No moves in this run yet", mid, Muted);
            return;
        }
        // Arrived is the outcome (bold); sent is the attempt (muted).
        L(r.x, r.y + 22f, 118f, 28f, "Arrived " + arrived, bold, Ink);
        L(r.x + 118f, r.y + 22f, r.width - 118f, 28f, "of " + started + " sent", mid, Muted);
        L(r.x, r.y + 50f, r.width, 24f, "En route now " + s.Relocating, mid, s.Relocating > 0 ? Amber : Muted);
        if (!showTargets) return;
        L(r.x, r.y + 78f, r.width, 20f, "Top targets, arrived/sent", small, Muted);
        L(r.x, r.y + 98f, r.width, 24f, TopTargets(s), mid, Ink);
    }

    private void Wait(Rect r, TaxiAssignmentEffectsSnapshot s)
    {
        L(r.x, r.y, r.width, 20f, "MEAN WAIT", small, Muted);
        if (s == null)
        {
            L(r.x, r.y + 20f, r.width, 38f, Dash, big, Muted);
            L(r.x, r.y + 58f, r.width, 22f, "Loading...", small, Muted);
            return;
        }
        bool has = s.Requests > 0;
        string value = has ? s.MeanWait.ToString("0.0", CultureInfo.InvariantCulture) + " min" : Dash;
        L(r.x, r.y + 20f, r.width, 38f, value, big, has ? Ink : Muted);
        L(r.x, r.y + 58f, r.width, 22f, "n=" + s.Requests + " requests", small, Muted);
        L(r.x, r.y + 80f, r.width, 22f, "Open " + s.Unpicked + Dot + "Picked " + s.Picked, small, s.Unpicked > 0 ? Amber : Muted);
    }

    private void Grid(Rect r, TaxiAssignmentEffectsSnapshot s, int idle)
    {
        L(r.x, r.y, r.width, 20f, "IDLE TAXIS BY ZONE", small, Muted);
        const float gap = 4f, ch = 26f;
        float cw = (r.width - 2f * gap) / 3f;
        int count = s != null && s.Zones != null ? s.Zones.Length : 0;
        for (int i = 0; i < 9; i++)
        {
            float cx = r.x + (i % 3) * (cw + gap);
            float cy = r.y + 22f + (i / 3) * (ch + gap);
            Box(new Rect(cx, cy, cw, ch), CellBg);
            if (i < count)
            {
                var z = s.Zones[i];
                L(cx + 6f, cy, cw * 0.5f, ch, z.Id, small, Muted);
                L(cx + cw * 0.5f, cy, cw * 0.5f - 6f, ch, z.Idle.ToString(CultureInfo.InvariantCulture), num, z.Idle > 0 ? Ink : Muted);
            }
            else
            {
                L(cx + cw * 0.5f, cy, cw * 0.5f - 6f, ch, Dash, num, Muted);
            }
        }
        string sum = s == null
            ? "Idle " + Dash + " + Busy " + Dash + " + Repos " + Dash + " = " + Dash
            : "Idle " + idle + " + Busy " + s.Busy + " + Repos " + s.Relocating + " = " + (idle + s.Busy + s.Relocating);
        L(r.x, r.y + 112f, r.width, 22f, sum, small, s == null ? Muted : Ink);
    }

    private static string TopTargets(TaxiAssignmentEffectsSnapshot s)
    {
        if (s.Zones == null) return Dash;
        string text = null;
        int a = -1, b = -1;
        for (int pick = 0; pick < 3; pick++)
        {
            int best = -1;
            for (int i = 0; i < s.Zones.Length; i++)
            {
                if (i == a || i == b || s.Zones[i].Started <= 0) continue;
                if (best < 0 || s.Zones[i].Started > s.Zones[best].Started) best = i;
            }
            if (best < 0) break;
            var z = s.Zones[best];
            string item = z.Id + " " + z.Arrived + "/" + z.Started;
            text = text == null ? item : text + Dot + item;
            if (pick == 0) a = best; else b = best;
        }
        return text ?? Dash;
    }

    private static string Footer(TaxiAssignmentEffectsSnapshot s, bool failed, bool longHint)
    {
        if (s == null) return failed ? "No sample yet: last update failed" : "Loading... waiting for first sample";
        int m = s.Minute < 0 ? 0 : s.Minute;
        string time = ((m / 60) % 24).ToString("00", CultureInfo.InvariantCulture) + ":" + (m % 60).ToString("00", CultureInfo.InvariantCulture);
        string text = "Sample sim " + time + Dot + "Preset " + s.Preset + Dot + "Live observation";
        if (longHint) text += Dot + "use fixed runs for OFF/ON comparison";
        return failed ? "STALE (update failed)" + Dot + text : text;
    }

    private static void L(float x, float y, float w, float h, string text, GUIStyle style, Color color)
    {
        GUI.color = color;
        GUI.Label(new Rect(x, y, w, h), text, style);
    }

    private static void Box(Rect r, Color color)
    {
        GUI.color = color;
        GUI.DrawTexture(r, Texture2D.whiteTexture);
    }

    private void EnsureStyles()
    {
        if (small != null) return;
        small = Make(16, FontStyle.Normal, TextAnchor.MiddleLeft, false);
        mid = Make(18, FontStyle.Normal, TextAnchor.MiddleLeft, false);
        bold = Make(18, FontStyle.Bold, TextAnchor.MiddleLeft, false);
        big = Make(30, FontStyle.Bold, TextAnchor.MiddleLeft, false);
        num = Make(18, FontStyle.Bold, TextAnchor.MiddleRight, false);
        wrap = Make(16, FontStyle.Normal, TextAnchor.UpperLeft, true);
    }

    // Private copies of the skin label, so the shared GUI.skin is never mutated.
    private static GUIStyle Make(int size, FontStyle fontStyle, TextAnchor anchor, bool wordWrap)
    {
        GUIStyle style = new GUIStyle(GUI.skin.label);
        style.fontSize = size;
        style.fontStyle = fontStyle;
        style.alignment = anchor;
        style.wordWrap = wordWrap;
        style.richText = false;
        style.padding = new RectOffset(0, 0, 0, 0);
        style.margin = new RectOffset(0, 0, 0, 0);
        style.normal.textColor = Color.white;
        return style;
    }
}
