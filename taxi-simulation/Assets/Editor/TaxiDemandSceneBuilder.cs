using System;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using Object = UnityEngine.Object;

internal static class TaxiDemandSceneBuilder
{
    private const string BaseScene = "Assets/Scenes/TaxiCity.unity";
    private const string DemandScene = "Assets/Scenes/TaxiDemandCity.unity";

    public static void Build()
    {
        if (AssetDatabase.LoadAssetAtPath<SceneAsset>(DemandScene) != null)
            throw new InvalidOperationException("TaxiDemandCity already exists. Edit it in Unity.");

        var points = AssetDatabase.LoadAssetAtPath<TextAsset>("Assets/DemandData/city_points.csv");
        var distributions = AssetDatabase.LoadAssetAtPath<TextAsset>("Assets/DemandData/point_distributions.csv");
        if (points == null || distributions == null)
            throw new InvalidOperationException("Generate both city demand input CSV files before creating the scene.");

        if (AssetDatabase.LoadAssetAtPath<SceneAsset>(BaseScene) == null)
            TaxiCityBuilder.Build();
        var scene = EditorSceneManager.OpenScene(BaseScene);
        Transform taxiGroup = GameObject.Find("Taxis").transform;
        Transform basePassengers = GameObject.Find("Passengers").transform;
        GameObject template = basePassengers.Find("Passenger 01").gameObject;
        var camera = GameObject.Find("Main Camera").GetComponent<Camera>();
        Object.DestroyImmediate(camera.GetComponent<TaxiCamera>());
        camera.transform.SetPositionAndRotation(new Vector3(0, 300, 0), Quaternion.Euler(90, 0, 0));
        camera.orthographicSize = 213;

        var root = new GameObject("Demand Simulation");
        template.transform.SetParent(root.transform, false);
        template.name = "Passenger Template";
        template.SetActive(false);
        Object.DestroyImmediate(basePassengers.gameObject);
        Object.DestroyImmediate(GameObject.Find("Taxi 01 Trip"));
        Object.DestroyImmediate(GameObject.Find("Passenger Drop-off"));

        var settings = new SerializedObject(root.AddComponent<TaxiDemandSimulation>());
        settings.FindProperty("cityPoints").objectReferenceValue = points;
        settings.FindProperty("pointDistributions").objectReferenceValue = distributions;
        settings.FindProperty("passengerTemplate").objectReferenceValue = template;
        settings.FindProperty("cityCamera").objectReferenceValue = camera;
        var taxiReferences = settings.FindProperty("taxis");
        taxiReferences.arraySize = taxiGroup.childCount;
        for (int i = 0; i < taxiGroup.childCount; i++)
        {
            Transform taxi = taxiGroup.GetChild(i);
            if (taxi.TryGetComponent(out TaxiTrip trip))
                Object.DestroyImmediate(trip);
            if (taxi.TryGetComponent(out TrafficLoop traffic))
                Object.DestroyImmediate(traffic);
            taxiReferences.GetArrayElementAtIndex(i).objectReferenceValue = taxi;
        }
        settings.ApplyModifiedPropertiesWithoutUndo();

        if (!EditorSceneManager.SaveScene(scene, DemandScene))
            throw new InvalidOperationException($"Could not save {DemandScene}.");
        EditorBuildSettings.scenes = new[]
        {
            new EditorBuildSettingsScene(DemandScene, true),
            new EditorBuildSettingsScene(BaseScene, true)
        };
        AssetDatabase.SaveAssets();
    }
}
