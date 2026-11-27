# Loop 10: Unity Time Calibration Implementation Plan

**Goal:** Calibrate only `k`, the minutes per Unity second, then evaluate the unchanged cap-30 policy on two untouched dates. Loop 9 at `k=5` had a minimum finite ETA of 83.5 minutes, zero starts under cap 30, and three ties. Improvement is not assumed; report ties and baseline wins unchanged.

**Provenance:** User approved this loop; Fable authored the design in the ignored output `output/sdlc/loop10/fable-plan.md`. Sol only records it here. This plan is not execution evidence.

**Worktree:** Keep the existing dirty main worktree; preserve unrelated changes. No whole-repository copy and no commit. Inspect `TaxiPolicySmoke`, LaneDrive, and `compare_taxi_policy.py` before implementation. Run core verification only, not blanket unrelated regressions.

## Task 1 — Freeze inputs (coordinator)

- [ ] Record SHA-256 of the vehicle-speed constants, CityLanes graph, and `city_points.csv` in `output/sdlc/loop10/freeze.json`. Keep vehicle speed, graph, cap 30, preset 3, sample 0.002, and seed 1907 fixed. Recheck hashes through the experiment; any change invalidates measurement and fit.
- [ ] Enforce order: freeze → measure → fit and freeze scale → validate → policy holdout. Do not generate or inspect ON/OFF pair results before scale freeze.

## Task 2 — Probe and runtime plumbing (same Unity worker, sequential)

- [ ] Add opt-in batch entry `-executeMethod TaxiPolicySmoke.ProbeRoutes -taxiProbeOut <absolute-output-directory>`. Write `probe_routes.csv` with `origin,destination,berth,frames,unity_seconds,route_units`. Use the paid-trip LaneDrive CurbStop→ToStop route at fixed frames without traffic vehicles. Measure all 72 directed non-diagonal pairs, across actual taxi berths where possible; use the per-pair median Unity seconds.
- [ ] Run the same probe command twice; require byte-identical CSVs and finite positive times for all 72 pairs.
- [ ] Add `-taxiLoopMinutesPerSecond <k>`; omission retains baseline rate 5 and existing behavior. Store the effective float as a round-trip string in existing `eta_settings.csv`; do not change the `run.csv` schema. Check that driving clock, ETA, and pickup/drop-off dwell use consistent conversion, with ticks and calls still expressed in simulation minutes. Budget Unity lock time for the 07:00–22:30 day at roughly `5/k` times baseline wall time.
- [ ] For all Unity executions (probe, focused tests, holdout and fixtures), close editors, take shared `unity-editor` lock through script exit, and do not pass `-quit`.

## Task 3 — Aggregate TLC durations (data worker; parallel with Task 2)

- [ ] Add `module2_preprocessing/build_od_durations.py`, reusing `build_replay_calls.py` naive NYC timestamp validation and zone filtering. Read only pickup/drop-off datetimes and PU/DO IDs from local `fhvhv_tripdata_2025-01.parquet`. Keep pickups 07:00–22:00 in the nine zones, with non-diagonal OD only. Preregister invalid-duration rules (including nonpositive durations) in the manifest before extraction. Emit counts and median minutes by date and directed pair; compute pooled split medians from trips, not medians of daily medians.
- [ ] Partition January 2025: Jan 1–19 fit; Jan 20–26 date check; Jan 27–29 excluded (Loop 9); Jan 30 and 31 policy OFF/ON holdout only. Verify date boundaries, zone mapping, duration rules and counts with focused tests.

## Task 4 — Fit, freeze, then validate (fit worker; after both measurement inputs)

- [ ] Add `scripts/fit_loop10_time_scale.py`. For fit pairs with `n>=30` trips, compute `k = median_pairs(TLC fit median minutes / probe median Unity seconds)`; publish pair counts and all exclusions. No optimization or policy outcomes as inputs.
- [ ] Freeze `output/sdlc/loop10/scale.json` with `k`, IQR of pair ratios, input hashes and current code commit reference (record existing HEAD, not a new commit; identify dirty implementation separately). Do not revise `k`. Verify the frozen file predates every pair directory and its hash remains unchanged.
- [ ] Date check: compare Jan 20–26 pair medians with `k × probe`; report median absolute log ratio and pair residuals with counts and exclusions. OD check: sort all 72 directed pairs lexicographically by `(origin,destination)`, reserve every fourth (1-based positions 4, 8, …, 72), fit auxiliary `k'` on remaining eligible fit pairs and predict eligible reserved pairs; disclose ineligible pairs without replacing them. Main `k` uses all eligible fit pairs. Test threshold, split, deterministic selection and median calculation. Poor validation is a limitation, not a reason to refit.
- [ ] State limitations: TLC includes real traffic; no-traffic Unity probe does not, so `k` absorbs congestion as a limited proxy. Traffic-enabled Unity runs may double-count delays, and one scalar cannot repair the nine-point grid’s mismatch with real geography.

## Task 5 — Policy holdout and cap evidence (Unity/experiment worker; after scale freeze and validation)

- [ ] Derive `scripts/run_loop10_scale.ps1` from `run_loop9_eta.ps1`, retaining `RequireFresh` and `AssertNoUnity`. Run `pwsh -File scripts/run_loop10_scale.ps1 -Phase All -OutputRoot output/sdlc/loop10/experiment -ScaleFile output/sdlc/loop10/scale.json` under the Unity lock.
- [ ] Run Jan 30 and Jan 31 OFF/ON with the same frozen `k` in both arms, identical frozen E1 predictions, three initial taxis, preset 3, cap 30 and Loop 9 ETA diagnostics. Check each `unity-command.txt`, effective `eta_settings.csv`, `verify_unity_dispatch_log.py` PASS, and exact calls/ticks/forecasts via `compare_taxi_policy.py --expected-*`. Repeat Jan 30 baseline and compare events byte-for-byte.
- [ ] Report unboarded count first, then mean observed wait through 22:30. Never pre-filter realized outcomes; retain late arrivals and report over30 explicitly (expected zero for successful boundary verification). In `eta_trips.csv`, verify natural accepted arrivals by actual elapsed time ≤30 and natural rejection by ETA > cap; record which branches actually occur.
- [ ] If the natural holdout does not show both branches, supplement only missing evidence. For a missing positive, use a targeted same-frozen-rate, cap-30 run if needed and check realized arrival ≤30. For a missing negative, use an old-rate (`k=5`) rerun at the original 30-minute cap or a separately documented lower-bound fixture (cutoff immediately below measured ETA). Put demonstrations in `experiment/fixture-boundary/`, label them “demonstration only, not effect evidence,” and keep them out of comparison tables. Never modify holdout settings or substitute fixture outcomes for holdout outcomes.

## Task 6 — Core verification and reporting (verification worker)

- [ ] Run focused Python and Unity checks for the changed aggregation, fitting, probe, rate, ETA and experiment paths. Under the Unity lock, replay one Loop 9 day with the flag omitted and verify byte-identical baseline behavior for existing artifacts. Do not run unrelated blanket suites.
- [ ] Independently run `formal/reposition_eta/verify.ps1 -OutPrefix output/sdlc/loop10/formal-replay`. Require Normal 3001 states, Boundary30 4 states, reproduced NoGate violation, and unchanged `chart.mmd`. Do not change the abstract ETA model or schema.
- [ ] Write `docs/results/loop10_scale_fit.csv`, `loop10_scale_validation.csv`, and `loop10_comparison.csv`; keep fixture results separate. Keep parquet, row-level extracts and Unity logs under `output/` only. Publish only aggregate counts and medians for TLC, without license/account strings or absolute user paths. Regenerate any masked Loop 9 diagnostic values from originals rather than citing damaged columns.

## Task 7 — Independent read-only review gate

- [ ] **Fable brief:** Review design fidelity and preregistration: single scalar, fixed inputs and thresholds, fit/freeze before policy pairs, correct date and OD splits, and no Jan 27–29 contamination.
- [ ] **Astra brief:** Independently review evidence and reproducibility: hashes, deterministic probe and baseline replay, matched arms, unfiltered realized outcomes, cap-30 evidence and clearly separated fixtures, focused checks and formal replay.
- [ ] Both reviewers check proxy limitations and conclusions for overclaiming. Do not promote results with unmet gates; record the gaps as limitations.
