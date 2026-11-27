using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.HighDefinition;
using UnityEngine.SceneManagement;

// An isolated asset inspection, not a modification of TaxiCity or its movement code.
internal static class TaxiCourseAssetEvidence
{
    private const string ClipPath = "Assets/animation/carwheel_move_1.anim";
    private const string KickboardClipPath = "Assets/animation/kickboard_fall_1.anim";
    private const string KickboardPrefabPath = "Assets/object/obs_kickboard_q.prefab";
    private const string AlternateKickboardPrefabPath = "Assets/object/obs_kickboard_1.prefab";
    private const string CoursePath = "Assets/effect/Kakao_MapSetting.prefab";
    private const string ObjectFolder = "Assets/object";
    private static readonly string[] PreferredPrefabs =
    {
        "Assets/object/car_taxi_1.prefab",
        "Assets/object/obs_car_1.prefab",
        "Assets/object/obs_car_2.prefab"
    };

    [Serializable] private sealed class AssetRef
    {
        public string path;
        public string guid;
    }

    [Serializable] private sealed class BindingRecord
    {
        public string path;
        public string property;
        public string type;
        public string resolvedTransform;
    }

    [Serializable] private sealed class WheelRecord
    {
        public string bindingPath;
        public string resolvedTransform;
        public float[] localRotationAt0;
        public float[] localRotationAt1;
        public float angleDegrees;
    }

    [Serializable] private sealed class VolumeRecord
    {
        public string hierarchyPath;
        public bool activeInHierarchy;
        public bool enabled;
        public bool isGlobal;
        public AssetRef prefabSource;
        public AssetRef profile;
        public string[] profileComponents;
    }

    [Serializable] private sealed class SceneComponentRecord
    {
        public string hierarchyPath;
        public string type;
        public bool activeInHierarchy;
        public AssetRef prefabSource;
    }

    [Serializable] private sealed class Manifest
    {
        public string status = "failed";
        public string error = "";
        public string note = "The supplied clip is vehicle wheel animation, not a scooter clip. Sampling is separate from TaxiCity's scripted movement.";
        public string kind = "wheel";
        public string outputDirectory;
        public AssetRef clip;
        public float clipLengthSeconds;
        public AssetRef coursePrefab;
        public AssetRef vehiclePrefab;
        public string vehicleAnimationRoot;
        public int candidatePrefabCount;
        public int candidatePrefabsInspected;
        public BindingRecord[] rotationBindings = Array.Empty<BindingRecord>();
        public WheelRecord[] wheels = Array.Empty<WheelRecord>();
        public float sampleTime0Seconds;
        public float sampleTime1Seconds;
        public VolumeRecord[] volumes = Array.Empty<VolumeRecord>();
        public SceneComponentRecord[] courseLightsAndProbes = Array.Empty<SceneComponentRecord>();
        public string image0 = "";
        public string image1 = "";
        public string imageStatus = "not attempted";
    }

    public static void Run()
    {
        string output = null;
        Scene scene = default;
        var result = new Manifest();
        int exitCode = 1;
        try
        {
            if (!Application.isBatchMode)
                throw new InvalidOperationException("Run in Unity batch mode.");
            output = CreateFreshOutputDirectory();
            result.outputDirectory = output;

            string kind = GetCourseKind();
            bool kickboard = kind == "kickboard";
            result.kind = kind;
            if (kickboard)
                result.note = "Standalone kickboard fall clip sampled on a matching asset hierarchy, separate from TaxiCity's scripted movement. The wheels field records all bound rotated transforms, not necessarily wheels. Images are optional visual context.";
            string clipPath = kickboard ? KickboardClipPath : ClipPath;
            AnimationClip clip = RequireAsset<AnimationClip>(clipPath);
            result.clip = Reference(clipPath);
            GameObject courseAsset = RequireAsset<GameObject>(CoursePath);
            result.coursePrefab = Reference(CoursePath);
            result.clipLengthSeconds = clip.length;
            if (!(clip.length > 0f) || float.IsInfinity(clip.length) || float.IsNaN(clip.length))
                throw new InvalidOperationException("The supplied clip has no finite positive duration.");

            EditorCurveBinding[] bindings = AnimationUtility.GetCurveBindings(clip)
                .Where(IsRotationBinding)
                .OrderBy(b => b.path, StringComparer.Ordinal)
                .ThenBy(b => b.propertyName, StringComparer.Ordinal)
                .ToArray();
            string[] wheelPaths = bindings.Select(b => b.path).Distinct(StringComparer.Ordinal).ToArray();
            result.rotationBindings = bindings.Select(b => new BindingRecord
            {
                path = b.path, property = b.propertyName, type = b.type.FullName, resolvedTransform = ""
            }).ToArray();
            if ((!kickboard && wheelPaths.Length != 4) || (kickboard && wheelPaths.Length == 0))
                throw new InvalidOperationException(kickboard
                    ? "The supplied kickboard clip has no Transform rotation binding paths."
                    : "Expected four distinct Transform rotation binding paths in the supplied wheel clip; found " + wheelPaths.Length + ".");

            scene = EditorSceneManager.NewPreviewScene();
            var course = PrefabUtility.InstantiatePrefab(courseAsset, scene) as GameObject;
            if (course == null)
                throw new InvalidOperationException("Could not instantiate the course effect prefab in the preview scene.");
            InspectCourse(course, result);
            if (!result.volumes.Any(v => v.isGlobal && v.profile != null && v.profile.guid.Length != 0 && v.profileComponents.Length != 0))
                throw new InvalidOperationException("The instantiated course prefab has no global Volume with a nonempty persistent profile. See manifest for inspected volumes.");

            if (!AssetDatabase.IsValidFolder(ObjectFolder))
                throw new InvalidOperationException("Restored vehicle prefab folder is missing: " + ObjectFolder);
            string[] folders = kickboard ? new[] { "Assets" } : new[] { ObjectFolder };
            IEnumerable<string> candidateGuids = AssetDatabase.FindAssets("t:Prefab", folders);
            if (kickboard)
                candidateGuids = candidateGuids.Concat(AssetDatabase.FindAssets("t:Model", folders));
            string[] discovered = candidateGuids
                .Select(AssetDatabase.GUIDToAssetPath)
                .Where(p => !string.IsNullOrEmpty(p))
                .Distinct(StringComparer.Ordinal)
                .OrderBy(p => p, StringComparer.Ordinal)
                .ToArray();
            IEnumerable<string> preferred = kickboard ? new[] { KickboardPrefabPath, AlternateKickboardPrefabPath } : PreferredPrefabs;
            string[] candidates = preferred.Concat(discovered)
                .Distinct(StringComparer.Ordinal)
                .Where(p => AssetDatabase.LoadAssetAtPath<GameObject>(p) != null)
                .ToArray();
            result.candidatePrefabCount = candidates.Length;

            GameObject vehicle = null;
            Transform animationRoot = null;
            Transform[] wheels = null;
            foreach (string candidate in candidates)
            {
                result.candidatePrefabsInspected++;
                var instance = PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(candidate), scene) as GameObject;
                if (instance == null)
                    continue;
                foreach (Transform root in instance.GetComponentsInChildren<Transform>(true))
                {
                    if (!TryResolve(root, bindings, wheelPaths, out Transform[] found))
                        continue;
                    vehicle = instance;
                    animationRoot = root;
                    wheels = found;
                    result.vehiclePrefab = Reference(candidate);
                    result.vehicleAnimationRoot = HierarchyPath(root);
                    break;
                }
                if (vehicle != null)
                    break;
                UnityEngine.Object.DestroyImmediate(instance);
            }
            if (vehicle == null)
                throw new InvalidOperationException(kickboard
                    ? "No candidate prefab or model hierarchy directly resolves every kickboard rotation path and curve binding."
                    : "No restored Assets/object prefab or subroot directly resolves all four rotation paths and their curve bindings.");

            for (int i = 0; i < bindings.Length; i++)
                result.rotationBindings[i].resolvedTransform = HierarchyPath((Transform)AnimationUtility.GetAnimatedObject(animationRoot.gameObject, bindings[i]));

            // Sample the real clip on the matching genuine asset hierarchy. Search fixed fractions
            // because a rotated transform can return to its initial orientation at the end of a clip.
            // For kickboard, retain the sample with the largest total joint angular change.
            result.sampleTime0Seconds = 0f;
            clip.SampleAnimation(animationRoot.gameObject, 0f);
            Quaternion[] start = wheels.Select(w => w.localRotation).ToArray();
            Quaternion[] end = null;
            float bestAngleSum = 0f;
            for (int step = 1; step <= 16; step++)
            {
                float time = clip.length * step / 16f;
                clip.SampleAnimation(animationRoot.gameObject, time);
                Quaternion[] current = wheels.Select(w => w.localRotation).ToArray();
                float[] angles = start.Zip(current, Quaternion.Angle).ToArray();
                if (!angles.Any(angle => angle > 0.1f))
                    continue;
                float angleSum = angles.Sum();
                if (kickboard && angleSum <= bestAngleSum)
                    continue;
                result.sampleTime1Seconds = time;
                end = current;
                bestAngleSum = angleSum;
                if (!kickboard)
                    break;
            }
            if (end == null)
                throw new InvalidOperationException(kickboard
                    ? "No bound kickboard transform rotation changed by more than 0.1 degrees at the 16 deterministic sample times."
                    : "No bound wheel rotation changed by more than 0.1 degrees at the 16 deterministic sample times.");
            result.wheels = wheelPaths.Select((path, i) => new WheelRecord
            {
                bindingPath = path,
                resolvedTransform = HierarchyPath(wheels[i]),
                localRotationAt0 = QuaternionArray(start[i]),
                localRotationAt1 = QuaternionArray(end[i]),
                angleDegrees = Quaternion.Angle(start[i], end[i])
            }).ToArray();

            TryCapturePair(scene, vehicle, animationRoot, clip, output, result);
            result.status = "passed";
            exitCode = 0;
        }
        catch (Exception ex)
        {
            result.error = ex.ToString();
            Debug.LogError("TaxiCourseAssetEvidence failed: " + ex);
        }
        finally
        {
            if (scene.IsValid())
                EditorSceneManager.ClosePreviewScene(scene);
            if (output != null)
            {
                try
                {
                    string json = JsonUtility.ToJson(result, true);
                    string manifestPath = Path.Combine(output, "manifest.json");
                    File.WriteAllText(manifestPath, json + "\n", new System.Text.UTF8Encoding(false));
                    Debug.Log("TaxiCourseAssetEvidence manifest: " + manifestPath + "\n" + json);
                }
                catch (Exception ex)
                {
                    exitCode = 1;
                    Debug.LogError("Could not write TaxiCourseAssetEvidence manifest: " + ex);
                }
            }
            EditorApplication.Exit(exitCode);
        }
    }

    private static string GetCourseKind()
    {
        string value = null;
        string[] args = Environment.GetCommandLineArgs();
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] != "-taxiCourseKind")
                continue;
            if (value != null || i + 1 >= args.Length || args[i + 1].StartsWith("-", StringComparison.Ordinal))
                throw new ArgumentException("Specify -taxiCourseKind at most once followed by wheel or kickboard.");
            value = args[++i];
        }
        if (value == null)
            return "wheel";
        if (value != "wheel" && value != "kickboard")
            throw new ArgumentException("-taxiCourseKind must be wheel or kickboard.");
        return value;
    }

    private static string CreateFreshOutputDirectory()
    {
        string value = null;
        string[] args = Environment.GetCommandLineArgs();
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] != "-taxiCourseOut")
                continue;
            if (value != null || i + 1 >= args.Length || args[i + 1].StartsWith("-", StringComparison.Ordinal))
                throw new ArgumentException("Specify -taxiCourseOut exactly once followed by a fresh absolute directory.");
            value = args[++i];
        }
        if (string.IsNullOrEmpty(value) || !Path.IsPathFullyQualified(value))
            throw new ArgumentException("-taxiCourseOut must be a fresh absolute directory.");
        string full = Path.GetFullPath(value);
        // Do not let evidence files be imported as production project assets.
        string project = Path.GetFullPath(Path.Combine(Application.dataPath, ".."))
            .TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
        StringComparison comparison = Application.platform == RuntimePlatform.WindowsEditor
            ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
        if (string.Equals(full.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar), project, comparison) ||
            full.StartsWith(project + Path.DirectorySeparatorChar, comparison))
            throw new ArgumentException("Choose an output directory outside the Unity project.");
        if (Directory.Exists(full) || File.Exists(full))
            throw new IOException("Output path must not already exist: " + full);
        Directory.CreateDirectory(full);
        return full;
    }

    private static T RequireAsset<T>(string path) where T : UnityEngine.Object
    {
        T asset = AssetDatabase.LoadAssetAtPath<T>(path);
        if (asset == null || string.IsNullOrEmpty(AssetDatabase.AssetPathToGUID(path)))
            throw new InvalidOperationException("Missing restored asset or GUID: " + path);
        return asset;
    }

    private static AssetRef Reference(string path)
    {
        return new AssetRef { path = path ?? "", guid = string.IsNullOrEmpty(path) ? "" : AssetDatabase.AssetPathToGUID(path) };
    }

    private static AssetRef SourceReference(UnityEngine.Object instance)
    {
        UnityEngine.Object source = PrefabUtility.GetCorrespondingObjectFromSource(instance);
        return Reference(source == null ? "" : AssetDatabase.GetAssetPath(source));
    }

    private static bool IsRotationBinding(EditorCurveBinding binding)
    {
        if (binding.type != typeof(Transform))
            return false;
        string p = binding.propertyName;
        return p.StartsWith("m_LocalRotation", StringComparison.Ordinal) ||
               p.StartsWith("localEulerAngles", StringComparison.Ordinal) ||
               p.StartsWith("m_LocalEulerAngles", StringComparison.Ordinal);
    }

    private static bool TryResolve(Transform root, EditorCurveBinding[] bindings, string[] paths, out Transform[] wheels)
    {
        wheels = paths.Select(p => p.Length == 0 ? root : root.Find(p)).ToArray();
        if (wheels.Any(w => w == null) || wheels.Distinct().Count() != paths.Length)
            return false;
        foreach (EditorCurveBinding binding in bindings)
        {
            int index = Array.IndexOf(paths, binding.path);
            if (index < 0 || AnimationUtility.GetAnimatedObject(root.gameObject, binding) != wheels[index])
                return false;
        }
        return true;
    }

    private static void InspectCourse(GameObject course, Manifest result)
    {
        result.volumes = course.GetComponentsInChildren<Volume>(true).Select(v =>
        {
            VolumeProfile profile = v.sharedProfile;
            return new VolumeRecord
            {
                hierarchyPath = HierarchyPath(v.transform),
                activeInHierarchy = v.gameObject.activeInHierarchy,
                enabled = v.enabled,
                isGlobal = v.isGlobal,
                prefabSource = SourceReference(v),
                profile = Reference(profile == null ? "" : AssetDatabase.GetAssetPath(profile)),
                profileComponents = profile == null ? Array.Empty<string>() : profile.components
                    .Where(c => c != null).Select(c => c.GetType().FullName).ToArray()
            };
        }).ToArray();
        var components = new List<Component>();
        components.AddRange(course.GetComponentsInChildren<Light>(true));
        components.AddRange(course.GetComponentsInChildren<ReflectionProbe>(true));
        components.AddRange(course.GetComponentsInChildren<LightProbeGroup>(true));
        result.courseLightsAndProbes = components.Select(c => new SceneComponentRecord
        {
            hierarchyPath = HierarchyPath(c.transform),
            type = c.GetType().FullName,
            activeInHierarchy = c.gameObject.activeInHierarchy,
            prefabSource = SourceReference(c)
        }).ToArray();
    }

    private static string HierarchyPath(Transform transform)
    {
        var names = new List<string>();
        for (Transform t = transform; t != null; t = t.parent)
            names.Add(t.name);
        names.Reverse();
        return string.Join("/", names);
    }

    private static float[] QuaternionArray(Quaternion q) => new[] { q.x, q.y, q.z, q.w };

    private static void TryCapturePair(Scene scene, GameObject vehicle, Transform root, AnimationClip clip, string output, Manifest result)
    {
        if (SystemInfo.graphicsDeviceType == GraphicsDeviceType.Null)
        {
            result.imageStatus = "not captured: null graphics device";
            return;
        }
        GameObject cameraObject = null;
        string imagePrefix = result.kind == "kickboard" ? "kickboard" : "wheel";
        string path0 = Path.Combine(output, imagePrefix + "_sample_0.png");
        string path1 = Path.Combine(output, imagePrefix + "_sample_1.png");
        try
        {
            Renderer[] renderers = vehicle.GetComponentsInChildren<Renderer>(true)
                .Where(r => r.enabled && r.gameObject.activeInHierarchy).ToArray();
            if (renderers.Length == 0)
                throw new InvalidOperationException("The matching prefab has no active enabled renderers.");
            Bounds bounds = renderers[0].bounds;
            foreach (Renderer renderer in renderers.Skip(1))
                bounds.Encapsulate(renderer.bounds);
            float radius = bounds.extents.magnitude;
            if (!(radius > 0.001f) || float.IsInfinity(radius) || float.IsNaN(radius))
                throw new InvalidOperationException("The matching prefab has invalid renderer bounds.");

            cameraObject = new GameObject("TaxiCourseEvidenceCamera");
            SceneManager.MoveGameObjectToScene(cameraObject, scene);
            Camera camera = cameraObject.AddComponent<Camera>();
            camera.scene = scene;
            camera.orthographic = true;
            camera.orthographicSize = radius * 1.35f;
            camera.nearClipPlane = 0.01f;
            camera.farClipPlane = Mathf.Max(100f, radius * 12f);
            Vector3 direction = new Vector3(1.7f, 1.1f, 2.4f).normalized;
            camera.transform.position = bounds.center + direction * (radius * 3.5f);
            camera.transform.rotation = Quaternion.LookRotation(bounds.center - camera.transform.position, Vector3.up);
            var hd = cameraObject.AddComponent<HDAdditionalCameraData>();
            hd.clearColorMode = HDAdditionalCameraData.ClearColorMode.Color;
            hd.backgroundColorHDR = new Color(.22f, .32f, .41f);

            clip.SampleAnimation(root.gameObject, result.sampleTime0Seconds);
            Capture(camera, path0);
            clip.SampleAnimation(root.gameObject, result.sampleTime1Seconds);
            Capture(camera, path1);
            result.image0 = path0;
            result.image1 = path1;
            result.imageStatus = "captured using the existing StandardRequest/RenderTexture method; images are optional visual context";
        }
        catch (Exception ex)
        {
            // The numerical proof does not depend on graphics availability in batch mode.
            try { if (File.Exists(path0)) File.Delete(path0); } catch (IOException) { }
            try { if (File.Exists(path1)) File.Delete(path1); } catch (IOException) { }
            result.imageStatus = "not captured: " + ex.Message;
            Debug.LogWarning("Optional " + result.kind + " images unavailable: " + ex);
        }
        finally
        {
            if (cameraObject != null)
                UnityEngine.Object.DestroyImmediate(cameraObject);
        }
    }

    // Same rendering approach as TaxiDemandSmoke.CaptureEvidence, with an explicit
    // preview-scene camera instead of Camera.main from the production scene.
    private static void Capture(Camera camera, string path)
    {
        RenderTexture previous = RenderTexture.active;
        RenderTexture target = null;
        Texture2D image = null;
        try
        {
            target = RenderTexture.GetTemporary(1400, 1020, 24, RenderTextureFormat.ARGB32);
            var request = new RenderPipeline.StandardRequest { destination = target };
            if (!RenderPipeline.SupportsRenderRequest(camera, request))
                throw new InvalidOperationException("The render pipeline does not support StandardRequest.");
            RenderPipeline.SubmitRenderRequest(camera, request);
            RenderTexture.active = target;
            image = new Texture2D(1400, 1020, TextureFormat.RGB24, false);
            image.ReadPixels(new Rect(0, 0, 1400, 1020), 0, 0);
            image.Apply();
            File.WriteAllBytes(path, image.EncodeToPNG());
        }
        finally
        {
            RenderTexture.active = previous;
            if (image != null)
                UnityEngine.Object.DestroyImmediate(image);
            if (target != null)
                RenderTexture.ReleaseTemporary(target);
        }
    }
}
