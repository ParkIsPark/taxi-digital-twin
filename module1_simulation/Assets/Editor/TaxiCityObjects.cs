using System;
using UnityEditor;
using UnityEngine;
using Object = UnityEngine.Object;

internal static class TaxiCityObjects
{
    public static GameObject ImportPrefab(string path, string name, Transform parent = null)
    {
        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(path);
        if (prefab == null)
            throw new InvalidOperationException($"Required city asset is missing or could not be loaded: {path}");

        var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
        instance.name = name;
        if (parent != null)
            instance.transform.SetParent(parent, true);
        return instance;
    }

    public static Transform CreateAnchor(string name, Transform parent, Vector3 position)
    {
        var anchor = new GameObject(name).transform;
        anchor.SetParent(parent, false);
        anchor.position = position;
        return anchor;
    }

    public static GameObject CreatePassenger(string name, Transform parent, Vector3 position, Material outfit,
        Material trousers, Material skin)
    {
        Transform passenger = CreateAnchor(name, parent, position);
        Piece("Coat", PrimitiveType.Capsule, passenger, new Vector3(0, 1.04f, 0), new Vector3(.42f, .33f, .31f), outfit);
        Piece("Head", PrimitiveType.Sphere, passenger, new Vector3(0, 1.53f, 0), new Vector3(.28f, .30f, .28f), skin);
        Piece("Left leg", PrimitiveType.Capsule, passenger, new Vector3(-.10f, .38f, 0), new Vector3(.15f, .38f, .17f), trousers);
        Piece("Right leg", PrimitiveType.Capsule, passenger, new Vector3(.10f, .38f, 0), new Vector3(.15f, .38f, .17f), trousers);
        Piece("Left arm", PrimitiveType.Capsule, passenger, new Vector3(-.25f, .99f, 0), new Vector3(.14f, .28f, .15f), outfit);
        Piece("Right arm", PrimitiveType.Capsule, passenger, new Vector3(.25f, .99f, 0), new Vector3(.14f, .28f, .15f), outfit);
        return passenger.gameObject;
    }

    public static GameObject CreateCar(string name, Transform parent, Material paint, Material dark, bool van)
    {
        Transform car = CreateAnchor(name, parent, Vector3.zero);
        float roofHeight = van ? 1.48f : 1.13f;
        Piece("Body", PrimitiveType.Cube, car, new Vector3(0, .65f, 0), new Vector3(1.68f, .65f, 4.0f), paint);
        Piece("Windows", PrimitiveType.Cube, car, new Vector3(0, roofHeight, -.24f),
            new Vector3(1.50f, van ? 1f : .5f, van ? 3.1f : 2.05f), dark);
        Piece("Roof", PrimitiveType.Cube, car, new Vector3(0, roofHeight + (van ? .51f : .26f), -.24f),
            new Vector3(1.51f, .09f, van ? 3.13f : 2.08f), paint);
        foreach (float x in new[] { -.78f, .78f })
        {
            foreach (float z in new[] { -1.23f, 1.23f })
            {
                Transform wheel = Piece("Wheel", PrimitiveType.Cylinder, car, new Vector3(x, .32f, z),
                    new Vector3(.62f, .14f, .62f), dark).transform;
                wheel.localRotation = Quaternion.Euler(0, 0, 90);
            }
        }

        return car.gameObject;
    }

    public static GameObject Piece(string name, PrimitiveType shape, Transform parent, Vector3 position,
        Vector3 scale, Material material)
    {
        GameObject piece = GameObject.CreatePrimitive(shape);
        piece.name = name;
        piece.transform.SetParent(parent, false);
        piece.transform.localPosition = position;
        piece.transform.localScale = scale;
        piece.GetComponent<Renderer>().sharedMaterial = material;
        Object.DestroyImmediate(piece.GetComponent<Collider>());
        return piece;
    }

    public static Material CreateMaterial(string assetPath, Color color, bool unlit = false)
    {
        string shaderName = unlit ? "HDRP/Unlit" : "HDRP/Lit";
        Shader shader = Shader.Find(shaderName);
        if (shader == null)
            throw new InvalidOperationException($"HDRP shader could not be loaded: {shaderName}");

        Material material = AssetDatabase.LoadAssetAtPath<Material>(assetPath);
        if (material == null)
        {
            material = new Material(shader);
            AssetDatabase.CreateAsset(material, assetPath);
        }

        material.SetColor(unlit ? "_UnlitColor" : "_BaseColor", color);
        EditorUtility.SetDirty(material);
        return material;
    }
}
