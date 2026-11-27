using System;
using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

// Static evidence only: this audit neither enters play mode nor modifies or saves a scene.
internal static class TaxiSubmissionAudit
{
    private const string City = "Assets/Scenes/TaxiCity.unity";
    private const string Demand = "Assets/Scenes/TaxiDemandCity.unity";
    private const string Wheel = "Assets/animation/carwheel_move_1.anim";
    private const string Effect = "Assets/effect/Kakao_MapSetting.prefab";
    private const string MapName = "Codyssey 3×3 City";
    private const int ScooterLimit = 32;

    [Serializable]
    private sealed class Report
    {
        public int schemaVersion = 1;
        public string status = "failed";
        public string scope = "Static edit-mode evidence; active GameObjects in TaxiCity only. No runtime behavior was observed.";
        public string scene = City;
        public bool sceneOpened;
        public bool censusPassed;
        public CensusGroup[] census = new CensusGroup[0];
        public GridEvidence grid = new GridEvidence();
        public SceneDependencies cityDependencies = new SceneDependencies { scene = City };
        public SceneDependencies demandDependencies = new SceneDependencies { scene = Demand };
        public AssetEvidence wheel = new AssetEvidence { path = Wheel };
        public AssetEvidence effect = new AssetEvidence { path = Effect };
        public AssetEvidence[] scooterClips = new AssetEvidence[0];
        public bool scooterSearchCompleted;
        public bool scooterResultsTruncated;
        public int activeAnimators;
        public int activeAnimatorsWithController;
        public bool runtimeBehaviorObserved;
        public string[] warnings = new string[0];
    }

    [Serializable]
    private sealed class CensusGroup
    {
        public string category;
        public int requiredNames;
        public int presentNames;
        public int activeMatchingObjects;
        public string[] missingNames;
        public bool passed;
    }

    [Serializable]
    private sealed class GridEvidence
    {
        public string mapRootName = MapName;
        public int activeMapRoots;
        public string source = "TaxiCityBuilder imports street_main_1.prefab as Codyssey 3×3 City";
        public string evidenceKind = "not inspected";
        public string[] labels = new string[0];
        public int distinctCandidateBlockNames;
        public bool geometryVerified;
    }

    [Serializable]
    private sealed class SceneDependencies
    {
        public string scene;
        public bool sceneExists;
        public bool checkedSuccessfully;
    }

    [Serializable]
    private sealed class AssetEvidence
    {
        public string path;
        public bool assetExists;
        public bool cityDirectDependency;
        public bool cityReachableDependency;
        public bool demandDirectDependency;
        public bool demandReachableDependency;
        public int activeAnimatorsReferencingClip;
        public int enabledAnimatorsReferencingClip;
        public int activePrefabInstanceRoots;
        public bool runtimePlaybackObserved;
    }

    public static void Run()
    {
        if (!Application.isBatchMode)
        {
            Debug.LogError("Taxi submission audit requires batch mode.");
            throw new InvalidOperationException("Taxi submission audit requires batch mode.");
        }

        FileStream output = null;
        var report = new Report();
        var warnings = new List<string>();
        int exitCode = 1;
        try
        {
            string outputPath = ReadOutputPath();
            // Open exclusively and never truncate existing evidence. A new or empty file is required.
            output = new FileStream(outputPath, FileMode.OpenOrCreate, FileAccess.Write, FileShare.None);
            if (output.Length != 0)
                throw new InvalidOperationException("Output must be a new or empty file.");
            if (EditorApplication.isPlayingOrWillChangePlaymode)
                throw new InvalidOperationException("Audit requires stable edit mode.");

            Inspect(report, warnings);
            exitCode = report.censusPassed ? 0 : 1;
            report.status = exitCode == 0 ? "passed_static_census" : "failed_static_census";
        }
        catch (Exception exception)
        {
            Debug.LogException(exception);
            // Exception messages and output paths can contain personal filesystem locations.
            warnings.Add("Audit could not complete; check the batch log and output argument. No exception details are included.");
            report.status = "error";
            report.censusPassed = false;
            exitCode = 1;
        }
        finally
        {
            report.warnings = warnings.ToArray();
            if (output != null)
            {
                try
                {
                    if (output.Length == 0)
                    {
                        byte[] bytes = System.Text.Encoding.UTF8.GetBytes(JsonUtility.ToJson(report, true));
                        output.Write(bytes, 0, bytes.Length);
                        output.Flush();
                    }
                }
                catch (Exception)
                {
                    exitCode = 1;
                    Debug.LogError("Taxi submission audit could not write evidence.");
                }
                finally { output.Dispose(); }
            }
        }

        if (exitCode == 0)
            Debug.Log("Taxi submission audit: static census passed; see evidence for limitations.");
        else
            Debug.LogError("Taxi submission audit failed; evidence may be unavailable or incomplete.");
        EditorApplication.Exit(exitCode);
    }

    private static string ReadOutputPath()
    {
        string[] args = Environment.GetCommandLineArgs();
        string value = null;
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] != "-taxiSubmissionAuditJson") continue;
            if (value != null || i + 1 >= args.Length || args[i + 1].StartsWith("-", StringComparison.Ordinal))
                throw new ArgumentException("Expected one output path.");
            value = args[++i];
        }
        if (string.IsNullOrEmpty(value) || !Path.IsPathRooted(value))
            throw new ArgumentException("Expected an absolute output path.");
        return value;
    }

    private static void Inspect(Report report, List<string> warnings)
    {
        if (AssetDatabase.LoadAssetAtPath<SceneAsset>(City) == null)
            throw new InvalidOperationException("Required scene missing.");
        Scene scene = EditorSceneManager.OpenScene(City, OpenSceneMode.Single);
        if (!scene.IsValid() || !scene.isLoaded)
            throw new InvalidOperationException("Required scene failed to open.");
        report.sceneOpened = true;

        var objects = new List<GameObject>();
        foreach (GameObject root in scene.GetRootGameObjects())
            CollectActive(root.transform, objects);

        var names = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (GameObject go in objects)
        {
            int count;
            names.TryGetValue(go.name, out count);
            names[go.name] = count + 1;
        }
        report.census = new[]
        {
            Group("passengers", Sequence("Passenger", 5), names),
            Group("taxis", Sequence("Taxi", 3), names),
            Group("sedans", Sequence("Sedan", 5), names),
            Group("suvs", Sequence("SUV", 5), names),
            Group("vans", Sequence("Van", 5), names),
            Group("pickups", Sequence("Pickup", 5), names),
            Group("autonomous vehicles", new[] { "Autonomous Vehicle" }, names),
            Group("obstacles", new[] { "Parked SUV", "Parked Truck" }, names)
        };
        report.censusPassed = true;
        foreach (CensusGroup group in report.census)
        {
            if (!group.passed) report.censusPassed = false;
            if (group.activeMatchingObjects > group.presentNames)
                warnings.Add("Duplicate active names found in " + group.category + "; matching objects are counted separately.");
        }
        InspectGrid(report.grid, objects, warnings);
        if (report.grid.activeMapRoots == 0)
        {
            report.censusPassed = false;
            warnings.Add("The builder's active city map root was not found.");
        }

        HashSet<string> cityDirect, cityReachable, demandDirect, demandReachable;
        Dependencies(report.cityDependencies, out cityDirect, out cityReachable, warnings);
        Dependencies(report.demandDependencies, out demandDirect, out demandReachable, warnings);
        var assets = new List<AssetEvidence> { report.wheel, report.effect };
        report.scooterClips = FindScooterClips(report, warnings);
        assets.AddRange(report.scooterClips);
        foreach (AssetEvidence asset in assets)
        {
            asset.assetExists = AssetDatabase.LoadMainAssetAtPath(asset.path) != null;
            asset.cityDirectDependency = cityDirect.Contains(asset.path);
            asset.cityReachableDependency = cityReachable.Contains(asset.path);
            asset.demandDirectDependency = demandDirect.Contains(asset.path);
            asset.demandReachableDependency = demandReachable.Contains(asset.path);
        }

        foreach (GameObject go in objects)
        {
            if (PrefabUtility.IsAnyPrefabInstanceRoot(go) &&
                string.Equals(PrefabUtility.GetPrefabAssetPathOfNearestInstanceRoot(go), Effect, StringComparison.OrdinalIgnoreCase))
                report.effect.activePrefabInstanceRoots++;
            foreach (Animator animator in go.GetComponents<Animator>())
            {
                report.activeAnimators++;
                RuntimeAnimatorController controller = animator.runtimeAnimatorController;
                if (controller == null) continue;
                report.activeAnimatorsWithController++;
                var clipPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (AnimationClip clip in controller.animationClips)
                    if (clip != null) clipPaths.Add(AssetDatabase.GetAssetPath(clip));
                foreach (AssetEvidence asset in assets)
                    if (clipPaths.Contains(asset.path))
                    {
                        asset.activeAnimatorsReferencingClip++;
                        if (animator.enabled) asset.enabledAnimatorsReferencingClip++;
                    }
            }
        }
        warnings.Add("Dependency reachability is not proof of an instantiated effect or animation playback; controller clip references are configuration, not observed playback.");
        warnings.Add("The TaxiDemandCity dependency graph is inspected without opening that scene; its runtime instances and controllers are not inspected.");
    }

    private static void CollectActive(Transform node, List<GameObject> result)
    {
        if (!node.gameObject.activeInHierarchy) return;
        result.Add(node.gameObject);
        for (int i = 0; i < node.childCount; i++) CollectActive(node.GetChild(i), result);
    }

    private static string[] Sequence(string prefix, int count)
    {
        var result = new string[count];
        for (int i = 0; i < count; i++) result[i] = prefix + " " + (i + 1).ToString("00");
        return result;
    }

    private static CensusGroup Group(string category, string[] expected, Dictionary<string, int> names)
    {
        var group = new CensusGroup { category = category, requiredNames = expected.Length };
        var missing = new List<string>();
        foreach (string name in expected)
        {
            int count;
            if (names.TryGetValue(name, out count))
            {
                group.presentNames++;
                group.activeMatchingObjects += count;
            }
            else missing.Add(name);
        }
        group.missingNames = missing.ToArray();
        group.passed = missing.Count == 0;
        return group;
    }

    private static void InspectGrid(GridEvidence grid, List<GameObject> objects, List<string> warnings)
    {
        var candidates = new SortedSet<string>(StringComparer.Ordinal);
        foreach (GameObject go in objects)
        {
            if (go.name == MapName) grid.activeMapRoots++;
            if (go.name.IndexOf("block", StringComparison.OrdinalIgnoreCase) < 0 || !SafeLabel(go.name)) continue;
            Transform parent = go.transform.parent;
            while (parent != null && parent.name != MapName) parent = parent.parent;
            if (parent != null) candidates.Add(go.name);
        }
        grid.distinctCandidateBlockNames = candidates.Count;
        if (candidates.Count >= 9)
        {
            var labels = new List<string>();
            foreach (string candidate in candidates)
            {
                labels.Add(candidate);
                if (labels.Count == 9) break;
            }
            grid.labels = labels.ToArray();
            grid.evidenceKind = "nine distinct existing active descendant names containing block; candidates only";
        }
        else
        {
            grid.labels = new[] { "row 1 column 1", "row 1 column 2", "row 1 column 3", "row 2 column 1", "row 2 column 2", "row 2 column 3", "row 3 column 1", "row 3 column 2", "row 3 column 3" };
            grid.evidenceKind = "rule labels only, not observed blocks";
        }
        warnings.Add("The 3×3 map name is builder evidence, not a geometric verification; candidate names or rule labels do not establish nine physical blocks.");
    }

    private static bool SafeLabel(string value)
    {
        if (string.IsNullOrEmpty(value) || value.Length > 80) return false;
        foreach (char c in value)
            if (!(char.IsLetterOrDigit(c) || c == ' ' || c == '_' || c == '-' || c == '(' || c == ')')) return false;
        return true;
    }

    private static void Dependencies(SceneDependencies info, out HashSet<string> direct, out HashSet<string> reachable, List<string> warnings)
    {
        direct = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        reachable = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        info.sceneExists = AssetDatabase.LoadAssetAtPath<SceneAsset>(info.scene) != null;
        if (!info.sceneExists)
        {
            warnings.Add("Dependency inspection unavailable: " + info.scene + " is missing.");
            return;
        }
        try
        {
            foreach (string path in AssetDatabase.GetDependencies(info.scene, false))
                if (!string.Equals(path, info.scene, StringComparison.OrdinalIgnoreCase)) direct.Add(path);
            foreach (string path in AssetDatabase.GetDependencies(info.scene, true))
                if (!string.Equals(path, info.scene, StringComparison.OrdinalIgnoreCase)) reachable.Add(path);
            info.checkedSuccessfully = true;
        }
        catch (Exception)
        {
            direct.Clear();
            reachable.Clear();
            warnings.Add("Dependency inspection failed for " + info.scene + ".");
        }
    }

    private static AssetEvidence[] FindScooterClips(Report report, List<string> warnings)
    {
        var paths = new SortedSet<string>(StringComparer.Ordinal);
        try
        {
            if (AssetDatabase.IsValidFolder("Assets/animation"))
                foreach (string guid in AssetDatabase.FindAssets("t:AnimationClip", new[] { "Assets/animation" }))
                {
                    string path = AssetDatabase.GUIDToAssetPath(guid);
                    if (!SafeAnimationPath(path)) continue;
                    string file = Path.GetFileNameWithoutExtension(path).ToLowerInvariant();
                    if (file.Contains("scooter") || file.Contains("kickboard") || file.Contains("kick_board") ||
                        file.Contains("kick-board") || file.Contains("킥보드")) paths.Add(path);
                }
            report.scooterSearchCompleted = true;
        }
        catch (Exception)
        {
            warnings.Add("Scooter clip discovery failed.");
            return new AssetEvidence[0];
        }
        var result = new List<AssetEvidence>();
        foreach (string path in paths)
        {
            if (result.Count == ScooterLimit) { report.scooterResultsTruncated = true; break; }
            result.Add(new AssetEvidence { path = path });
        }
        if (result.Count == 0)
            warnings.Add("No scooter-named .anim clip was found under Assets/animation; other names or locations were not searched.");
        if (report.scooterResultsTruncated) warnings.Add("Scooter clip evidence was limited to 32 paths.");
        return result.ToArray();
    }

    private static bool SafeAnimationPath(string path)
    {
        if (string.IsNullOrEmpty(path) || path.Length > 200 ||
            !path.StartsWith("Assets/animation/", StringComparison.OrdinalIgnoreCase) ||
            !path.EndsWith(".anim", StringComparison.OrdinalIgnoreCase) || path.Contains("..") || path.Contains("\\")) return false;
        foreach (char c in path)
            if (char.IsControl(c)) return false;
        return true;
    }
}
