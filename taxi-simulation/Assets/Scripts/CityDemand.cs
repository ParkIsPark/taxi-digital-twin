using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using UnityEngine;
using Random = System.Random;

internal sealed class DemandPoint
{
    public string Id { get; }
    public float StreetZ { get; }
    public Vector3 Stop { get; }
    public Vector3 WaitingArea { get; }

    public DemandPoint(string id, float streetZ, Vector3 stop, Vector3 waitingArea)
    {
        Id = id;
        StreetZ = streetZ;
        Stop = stop;
        WaitingArea = waitingArea;
    }
}

internal sealed class DemandCall
{
    public int Id;
    public readonly float Minute;
    public readonly DemandPoint Origin;
    public readonly DemandPoint Destination;
    public readonly int Passengers;
    public GameObject WaitingGroup;

    public DemandCall(float minute, DemandPoint origin, DemandPoint destination, int passengers)
    {
        Minute = minute;
        Origin = origin;
        Destination = destination;
        Passengers = passengers;
    }
}

internal static class CityDemand
{
    private sealed class Outcome
    {
        public string Value;
        public float Spread;
        public double Weight;
    }

    public static DemandPoint[] ReadPoints(TextAsset file)
    {
        DemandPoint[] points = ReadRows(file, "point_id,tlc_zone_id,neighborhood,street_z,stop_x,stop_z,spawn_x,spawn_z", 8)
            .Select(row => new DemandPoint(row[0], Number(row[3]),
                Road(Number(row[4]), Number(row[5])),
                new Vector3(Number(row[6]), .19f, Number(row[7])))).ToArray();
        if (points.Length != 9)
            throw new FormatException("The city must have nine service points.");
        return points;
    }

    public static List<DemandCall> Schedule(DemandPoint[] points, TextAsset file, string day, int seed,
        float sampleFraction, float start, float end)
    {
        var pointsById = points.ToDictionary(point => point.Id);
        var distributions = ReadRows(file, "point_id,day_type,kind,value,spread,probability,observed_frequency", 7)
            .Where(row => row[1] == day)
            .GroupBy(row => (row[0], row[2]))
            .ToDictionary(group => group.Key, group => group.Select(row => new Outcome
            {
                Value = row[3],
                Spread = Number(row[4]),
                Weight = Number(row[5])
            }).Where(outcome => outcome.Weight > 0).ToArray());
        var random = new Random(seed);
        var calls = new List<DemandCall>();
        foreach (DemandPoint point in points)
        {
            Outcome[] volume = GetDistribution("daily_volume");
            Outcome[] time = GetDistribution("time");
            Outcome[] destination = GetDistribution("destination");
            Outcome[] party = GetDistribution("party");
            int observedVolume = Integer(Sample(volume, random).Value);
            for (int i = 0; i < observedVolume; i++)
            {
                if (random.NextDouble() >= sampleFraction)
                    continue;

                Outcome component = Sample(time, random);
                float minute = (float)(Number(component.Value) + component.Spread * StandardNormal(random));
                minute = Mathf.Repeat(minute, 1440);
                if (minute < start || minute >= end)
                    continue;

                calls.Add(new DemandCall(minute, point, pointsById[Sample(destination, random).Value],
                    Integer(Sample(party, random).Value)));
            }

            Outcome[] GetDistribution(string kind)
            {
                if (!distributions.TryGetValue((point.Id, kind), out Outcome[] options) || options.Length == 0)
                    throw new FormatException($"Missing {day} {kind} distribution for {point.Id}.");
                return options;
            }
        }
        var sorted = calls.OrderBy(call => call.Minute).ToList();
        for (int i = 0; i < sorted.Count; i++)
            sorted[i].Id = i + 1;
        return sorted;
    }

    private static IEnumerable<string[]> ReadRows(TextAsset file, string header, int width)
    {
        string[] lines = file.text.Split('\n');
        if (lines[0].Trim().TrimStart('\uFEFF') != header)
            throw new FormatException($"Unexpected header in {file.name}.");

        foreach (string line in lines.Skip(1))
        {
            if (string.IsNullOrWhiteSpace(line))
                continue;
            string[] columns = line.TrimEnd('\r').Split(',');
            if (columns.Length != width)
                throw new FormatException($"Invalid row in {file.name}: {line}");
            yield return columns;
        }
    }

    private static Outcome Sample(Outcome[] choices, Random random)
    {
        double total = 0;
        foreach (Outcome choice in choices)
            total += choice.Weight;
        double threshold = random.NextDouble() * total;
        foreach (Outcome choice in choices)
        {
            threshold -= choice.Weight;
            if (threshold < 0)
                return choice;
        }
        return choices[choices.Length - 1];
    }

    private static double StandardNormal(Random random)
    {
        return Math.Sqrt(-2 * Math.Log(1 - random.NextDouble())) * Math.Cos(2 * Math.PI * random.NextDouble());
    }

    private static int Integer(string text) => int.Parse(text, CultureInfo.InvariantCulture);

    private static float Number(string text)
    {
        float value = float.Parse(text, CultureInfo.InvariantCulture);
        if (float.IsNaN(value) || float.IsInfinity(value))
            throw new FormatException($"Non-finite number: {text}");
        return value;
    }

    private static Vector3 Road(float x, float z) => new Vector3(x, .04f, z);
}
