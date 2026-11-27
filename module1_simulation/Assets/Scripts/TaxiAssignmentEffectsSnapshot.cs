internal sealed class TaxiAssignmentEffectsSnapshot
{
    internal readonly int Minute;
    internal readonly int Requests;
    internal readonly int Unpicked;
    internal readonly int Picked;
    internal readonly int Busy;
    internal readonly int Relocating;
    internal readonly int Preset;
    internal readonly double MeanWait;
    internal readonly Zone[] Zones;

    internal readonly struct Zone
    {
        internal readonly string Id;
        internal readonly int Idle;
        internal readonly int Started;
        internal readonly int Arrived;

        internal Zone(string id, int idle, int started, int arrived)
        {
            Id = id;
            Idle = idle;
            Started = started;
            Arrived = arrived;
        }
    }

    internal TaxiAssignmentEffectsSnapshot(
        int minute,
        int requests,
        int unpicked,
        int picked,
        int busy,
        int relocating,
        int preset,
        double meanWait,
        Zone[] zones)
    {
        Minute = minute;
        Requests = requests;
        Unpicked = unpicked;
        Picked = picked;
        Busy = busy;
        Relocating = relocating;
        Preset = preset;
        MeanWait = meanWait;
        Zones = zones;
    }
}
