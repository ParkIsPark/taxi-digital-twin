using System;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.HighDefinition;
using static TaxiCityObjects;

internal static class TaxiCityBuilder
{
    private const string ScenePath = "Assets/Scenes/TaxiCity.unity";
    private const string Materials = "Assets/TaxiCityMaterials";
    private const string Taxi = "Assets/object/car_taxi_1.prefab";
    private const string Truck = "Assets/object/obs_car_1.prefab";
    private const string Suv = "Assets/object/obs_car_2.prefab";

    public static void Build()
    {
        if (AssetDatabase.LoadAssetAtPath<SceneAsset>(ScenePath) != null)
            throw new InvalidOperationException("TaxiCity already exists. Edit its objects and waypoints in the scene.");

        if (!AssetDatabase.IsValidFolder("Assets/Scenes"))
            AssetDatabase.CreateFolder("Assets", "Scenes");
        if (!AssetDatabase.IsValidFolder(Materials))
            AssetDatabase.CreateFolder("Assets", "TaxiCityMaterials");

        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        ImportPrefab("Assets/Map/street_main_1.prefab", "Codyssey 3×3 City");
        AddDaylight();

        Transform routes = new GameObject("Route Waypoints").transform;
        Transform trip = AddRoute("Taxi 01 Trip", routes, new[]
        {
            Road(-34, -76), Road(-9, -76), Road(0, -81), Road(13, -76),
            Road(43, -76), Road(53, -81)
        });
        Transform trafficRoute = AddRoute("Traffic Circuit", routes, new[]
        {
            Road(-77, -66), Road(75, -66), Road(86, -55), Road(86, 55),
            Road(75, 66), Road(-77, 66), Road(-88, 55), Road(-88, -55)
        });
        Transform oppositeRoute = AddRoute("Traffic Return Circuit", routes, new[]
        {
            Road(-98, -63), Road(-98, 67), Road(-87, 78), Road(87, 78),
            Road(98, 67), Road(98, -60), Road(88, -71), Road(-87, -71)
        });

        Material dark = Material("Charcoal", new Color(.13f, .17f, .22f));
        Material skin = Material("Skin", new Color(.66f, .46f, .33f));
        Material blue = Material("Blue", new Color(.16f, .50f, .75f));
        Material coral = Material("Coral", new Color(.85f, .30f, .21f));
        Material yellow = Material("Yellow", new Color(.95f, .64f, .16f));
        Material mint = Material("Mint", new Color(.15f, .92f, .6f), true);

        Transform passengers = new GameObject("Passengers").transform;
        GameObject passenger = CreatePassenger("Passenger 01", passengers, new Vector3(0, .18f, -85.65f), blue, dark, skin);
        CreatePassenger("Passenger 02", passengers, new Vector3(-23, .18f, -86.1f), yellow, dark, skin);
        CreatePassenger("Passenger 03", passengers, new Vector3(24, .18f, -86.1f), coral, dark, skin);
        CreatePassenger("Passenger 04", passengers, new Vector3(33, .18f, -86.1f), blue, dark, skin);
        CreatePassenger("Passenger 05", passengers, new Vector3(62, .18f, -86.1f), yellow, dark, skin);
        Transform dropoff = CreateAnchor("Passenger Drop-off", routes, new Vector3(53, .18f, -85.65f));
        Transform marker = CreateAnchor("Pickup Beacon", passengers, passenger.transform.position);
        var diamond = Piece("Diamond", PrimitiveType.Cube, marker, new Vector3(0, 2.55f, 0),
            new Vector3(.45f, .45f, .45f), mint);
        diamond.transform.localRotation = Quaternion.Euler(45, 35, 45);
        Piece("Pickup Spot", PrimitiveType.Cylinder, marker, new Vector3(0, .035f, 0),
            new Vector3(2.2f, .015f, 2.2f), mint);
        marker.gameObject.SetActive(false);

        Transform taxis = new GameObject("Taxis").transform;
        GameObject taxi = Vehicle(Taxi, "Taxi 01", taxis);
        PlaceAtStart(taxi.transform, trip);
        var taxiTrip = new SerializedObject(taxi.AddComponent<TaxiTrip>());
        var waypoints = taxiTrip.FindProperty("route");
        waypoints.arraySize = trip.childCount;
        for (int i = 0; i < trip.childCount; i++)
            waypoints.GetArrayElementAtIndex(i).objectReferenceValue = trip.GetChild(i);
        taxiTrip.FindProperty("pickupIndex").intValue = 2;
        taxiTrip.FindProperty("passenger").objectReferenceValue = passenger;
        taxiTrip.FindProperty("pickupMarker").objectReferenceValue = marker.gameObject;
        taxiTrip.FindProperty("dropoff").objectReferenceValue = dropoff;
        taxiTrip.ApplyModifiedPropertiesWithoutUndo();
        AddTraffic(Vehicle(Taxi, "Taxi 02", taxis), trafficRoute, .23f);
        AddTraffic(Vehicle(Taxi, "Taxi 03", taxis), oppositeRoute, .32f);

        Transform traffic = new GameObject("Traffic").transform;
        for (int i = 0; i < 5; i++)
        {
            AddTraffic(CreateCar($"Sedan {i + 1:00}", traffic, blue, dark, false), trafficRoute, (i + .25f) / 5);
            AddTraffic(Vehicle(Suv, $"SUV {i + 1:00}", traffic), trafficRoute, (i + .70f) / 5);
            AddTraffic(CreateCar($"Van {i + 1:00}", traffic, coral, dark, true), oppositeRoute, (i + .25f) / 5);
            AddTraffic(Vehicle(Truck, $"Pickup {i + 1:00}", traffic), oppositeRoute, (i + .75f) / 5);
        }

        GameObject autonomous = CreateCar("Autonomous Vehicle", traffic, yellow, dark, false);
        Piece("Roof Sensor", PrimitiveType.Cylinder, autonomous.transform, new Vector3(0, 1.47f, -.25f),
            new Vector3(.35f, .10f, .35f), mint);
        AddTraffic(autonomous, oppositeRoute, .88f);

        Transform obstacles = new GameObject("Obstacles").transform;
        Vehicle(Truck, "Parked Truck", obstacles).transform.SetPositionAndRotation(Road(-26, -82), Quaternion.Euler(0, 90, 0));
        Vehicle(Suv, "Parked SUV", obstacles).transform.SetPositionAndRotation(Road(33, -82), Quaternion.Euler(0, 90, 0));
        AddCamera(taxi.transform);

        EditorSceneManager.SaveScene(scene, ScenePath);
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
        AssetDatabase.SaveAssets();
    }

    private static Vector3 Road(float x, float z) => new Vector3(x, .04f, z);

    private static Material Material(string name, Color color, bool unlit = false) =>
        CreateMaterial($"{Materials}/{name}.mat", color, unlit);

    private static Transform AddRoute(string name, Transform parent, Vector3[] positions)
    {
        Transform route = CreateAnchor(name, parent, Vector3.zero);
        for (int i = 0; i < positions.Length; i++)
            CreateAnchor($"Waypoint {i + 1:00}", route, positions[i]);
        return route;
    }

    private static GameObject Vehicle(string prefabPath, string name, Transform parent)
    {
        var vehicle = CreateAnchor(name, parent, Vector3.zero);
        var model = ImportPrefab(prefabPath, "Model", vehicle);
        model.transform.localPosition = Vector3.zero;
        float bottom = float.PositiveInfinity;
        foreach (Renderer surface in model.GetComponentsInChildren<Renderer>())
            bottom = Mathf.Min(bottom, surface.bounds.min.y);
        model.transform.localPosition = new Vector3(0, -bottom, 0);
        return vehicle.gameObject;
    }

    private static void PlaceAtStart(Transform vehicle, Transform route)
    {
        Vector3 start = route.GetChild(0).position;
        Vector3 next = route.GetChild(1).position;
        vehicle.SetPositionAndRotation(start, Quaternion.LookRotation(next - start));
    }

    private static void AddTraffic(GameObject vehicle, Transform route, float fraction)
    {
        float total = 0;
        var lengths = new float[route.childCount];
        for (int i = 0; i < route.childCount; i++)
        {
            lengths[i] = Vector3.Distance(route.GetChild(i).position, route.GetChild((i + 1) % route.childCount).position);
            total += lengths[i];
        }

        float distance = fraction * total;
        int segment = 0;
        while (distance > lengths[segment])
            distance -= lengths[segment++];

        int next = (segment + 1) % route.childCount;
        Vector3 from = route.GetChild(segment).position;
        Vector3 to = route.GetChild(next).position;
        vehicle.transform.SetPositionAndRotation(Vector3.Lerp(from, to, distance / lengths[segment]),
            Quaternion.LookRotation(to - from));
        var movement = new SerializedObject(vehicle.AddComponent<TrafficLoop>());
        movement.FindProperty("route").objectReferenceValue = route;
        movement.FindProperty("nextWaypoint").intValue = next;
        movement.ApplyModifiedPropertiesWithoutUndo();
    }

    private static void AddDaylight()
    {
        var sun = new GameObject("Sun").AddComponent<Light>();
        sun.type = LightType.Directional;
        if (!sun.TryGetComponent<HDAdditionalLightData>(out _))
            sun.gameObject.AddComponent<HDAdditionalLightData>();
        sun.shadows = LightShadows.Soft;
        sun.lightUnit = LightUnit.Lux;
        sun.intensity = 95000;
        sun.color = new Color(1, .96f, .9f);
        sun.transform.rotation = Quaternion.Euler(54, -28, 0);
        RenderSettings.sun = sun;

        string profilePath = $"{Materials}/Daylight.asset";
        var profile = AssetDatabase.LoadAssetAtPath<VolumeProfile>(profilePath);
        if (profile == null)
        {
            profile = ScriptableObject.CreateInstance<VolumeProfile>();
            AssetDatabase.CreateAsset(profile, profilePath);
        }
        if (!profile.TryGet(out Exposure exposure))
        {
            exposure = profile.Add<Exposure>();
            AssetDatabase.AddObjectToAsset(exposure, profile);
        }
        exposure.mode.Override(ExposureMode.Fixed);
        exposure.fixedExposure.Override(13.2f);
        EditorUtility.SetDirty(exposure);
        EditorUtility.SetDirty(profile);
        var volume = new GameObject("Daylight Exposure").AddComponent<Volume>();
        volume.isGlobal = true;
        volume.sharedProfile = profile;
    }

    private static void AddCamera(Transform taxi)
    {
        var camera = new GameObject("Main Camera").AddComponent<Camera>();
        camera.tag = "MainCamera";
        camera.orthographic = true;
        camera.orthographicSize = 16;
        camera.farClipPlane = 450;
        camera.gameObject.AddComponent<AudioListener>();
        var hdCamera = camera.gameObject.AddComponent<HDAdditionalCameraData>();
        hdCamera.clearColorMode = HDAdditionalCameraData.ClearColorMode.Color;
        hdCamera.backgroundColorHDR = new Color(.22f, .32f, .41f);
        var follow = new SerializedObject(camera.gameObject.AddComponent<TaxiCamera>());
        follow.FindProperty("taxi").objectReferenceValue = taxi;
        Vector3 offset = new Vector3(2, 32, -5);
        follow.FindProperty("offset").vector3Value = offset;
        follow.ApplyModifiedPropertiesWithoutUndo();
        camera.transform.SetPositionAndRotation(taxi.position + offset, Quaternion.LookRotation(-offset));
    }
}
