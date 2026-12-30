# PID Tune 1.2 — Smart Tuning, Drone Health and Flight Coach

**Status** · Proposed specification for review · Baseline [1.1 user guide](GUIDE.md) at `674899c` · Target v1.2.0

[Scope](#1-scope-and-success) · [Functional requirements](#2-functional-requirements) · [Architecture](#3-technical-architecture) · [Validation](#4-validation-and-release-gates) · [Delivery plan](#5-development-plan) · [Backlog](#6-deferred-work) · [Decision rules](#7-operational-specification) · [Acceptance tests](#8-lot-acceptance-checklist) · [Release record](#9-release-evidence)

## 1. Scope and success

An ordinary Acro flight should answer three questions. What limited the drone's response? Which single change is worth testing next? Which part of a maneuver can the pilot practice? Every answer must lead back to a recorded interval or explain what evidence is missing. CHIRP remains an optional cross-check.

| Priority | Release commitment |
| --- | --- |
| P0 | Required foundation, trustworthy recommendations, regression testing and standalone delivery. Any failing gate blocks release of the affected capability. |
| P1 | Planned 1.2 features, including simple figures, coaching, personal evidence and mechanical trends. Explicit scope review required before deferral. |
| P2 | Optional rates analysis and INAV preview. Ship independently only when qualified. |
| P3 | Future research and integrations outside 1.2. |

### Baseline and evidence gaps

The 1.1 desktop already adds multiple imports, identifies duplicates, stores hardware profiles, reviews and references, compares stops, computes Welch and Wiener responses, tracks RPM orders, and offers exploratory numeric settings. Preserve these workflows. The open flight list currently lasts for one window. The qualified calibration registries in [gains](src/pid_tune/advisor/gains.py) and [filters](src/pid_tune/advisor/filters.py) are empty.

A preliminary local replay of [the corpus](data/blackbox) found 28 files, 29 decoded sessions, 17 sessions with a valid clock and free flight, and 15 with three-axis setpoint and gyro in degrees per second. Of these 15, 12 produced exploratory hypotheses and none yielded a qualified setting in the Advisor synthesis. These counts describe coverage on this sample. Increasing the number of suggestions alone is never a success criterion.

A temporary detector found 22 roll and 30 pitch rotation candidates across six files. No human labels were available. Only eight first file headers exposed eRPM and eight exposed unfiltered gyro. The corpus lacks the proposed Betaflight 2026 and INAV profiles. Lot A must reproduce the baseline, document any differences and acquire licensed fixtures before claiming coverage. The [historical audit](data/reference/audit-bbl-ae.csv) and [CHIRP comparisons](data/reference/diagnostic-confrontation.csv) are regression aids, with repeated sessions and axes.

### Main user journeys

1. **First flight** — Import a log, review recording quality, open the leading finding, inspect the relevant interval, choose one experiment or prepare a better recording.
2. **Returning pilot** — Reopen the library, select a drone and reference, verify configuration differences, compare matched attempts, then record whether the change helped.
3. **Practice** — Open Flight Coach, confirm a figure, replay the command and response, compare attempts and choose one exercise.
4. **Maintenance** — Mark a healthy reference, inspect a new vibration under comparable load and record a mechanical check before changing filters.

## 2. Functional requirements

### F01 · Import, library and identity

- Preserve Ctrl+O, drag and drop, multi-session import and guided selection. Add folder import with an explicit subfolder option, file count, progress, cancel and retry per failure. Skip directory symlink loops. A bad file must leave successful imports accessible.
- Restore open rows, active session, confirmed drone, filters and reference after restart. Search names and notes. Filter by profile, date, firmware, recording quality and review status. Keep undated flights distinct from dated flights.
- One row represents one file digest and session byte offset. Renaming a file updates its location. Identical names with different content remain separate. A missing source offers **Locate**, **Use cached data** when verified, and **Remove from library**. A replacement with a different digest starts a new record.
- Distinguish closing a row, forgetting a source and deleting derived cache data. Never modify the original log. Explain retained notes and profile links. Allow disabling restoration and clearing saved paths.
- Show a configuration difference summary before comparison. Separate known changes, missing values and incompatible units. Retain the existing explicit confirmation for uncertain drone identity.

### F02 · Firmware compatibility and recording assistant

Evaluate each capability separately for each session. Show **Available**, **Limited** or **Unavailable**, a reason, affected analyses and the next recording action. Keep the raw firmware string visible. Unknown builds default to the capabilities independently verified for them.

| Capability | Required evidence | Partial behavior |
| --- | --- | --- |
| Read and plot | Decodable frames, field definitions, reliable ordering | Show raw fields and damaged ranges. Disable time metrics on invalid clocks. |
| Tracking | Common time base, calibrated gyro and setpoint, known axes and eligible mode | Limit analysis to verified axes and intervals. |
| Spectral diagnosis | Valid cadence, sufficient contiguous support, known signal stage | Report the usable frequency band and unavailable bands. |
| RPM attribution | Valid per-motor telemetry, eRPM scale and pole pairs | Keep frequency and throttle observations. Suppress motor identity. |
| Filter replay | Known stage input, sample rate, filter type and active configuration | Show measured spectra only when replay is invalid. |
| Coaching | Free Acro, three-axis gyro and setpoint, valid orientation convention | Without verified RC input, describe commands only. |
| Numeric tuning | Reviewed firmware semantics, current setting, active mode, valid range and supporting evidence | Explain blocked parameters individually. |

From **Overview → Recording quality**, identify gaps, clipping, disabled fields, sample rate, usable duration and excluded modes. Offer firmware-specific instructions only for reviewed builds. Distinguish a missing channel from insufficient excitation. Save a checklist for the next flight. Re-evaluate it on import.

Qualify Betaflight revisions individually using header fixtures, field conversions, mode flags, PID scaling, D Min/Max, feedforward, TPA and filter semantics. Track source revision and decoder agreement. Use the [Betaflight Blackbox implementation](https://github.com/betaflight/betaflight/tree/master/src/main/blackbox) and [Explorer](https://github.com/betaflight/blackbox-log-viewer) as references. Production builds remain self-contained.

### F03 · Comparable intervals and signal quality

- Split on clock discontinuities, corrupt frames, arm transitions and mode changes. Keep free Acro and CHIRP separate. Exclude incomplete windows and record exclusions by reason and duration.
- Within each continuous interval tag throttle regime, steady motion, acceleration, rotation, reversal, stop, throttle recovery, possible propwash and motor clipping. Tags may overlap. Report unique exposure time so totals cannot double-count samples.
- For each axis and regime show command strength, usable samples, independent maneuvers and coverage. Use unsaturated intervals for nominal tracking. Keep saturated events visible as diagnostic evidence.
- Preserve the existing guided whole-session scope. Label expert selections with their bounds. Chart zoom alone must never silently change a recommendation.

### F04 · Differential diagnosis

Each finding contains a symptom, affected axis and regime, frequency or time range, count over eligible events, ranked explanations, supporting and contradicting measurements, missing checks and one next action. Rank by repeatability, severity and evidence quality. Group duplicates across axes while preserving axis details.

| Symptom | Required discrimination | First action |
| --- | --- | --- |
| Tracking lag | Raw versus aligned error, coherent delay, command slope, feedforward and motor margin | Inspect comparable accelerations. |
| Stop rebound | Return to neutral, counter-command, secondary gyro peak, D noise and clipping | Compare stops in the same direction. |
| High-throttle oscillation | Onset versus throttle, saturation, RPM orders and active TPA range | Inspect mechanical evidence and available margin. |
| Drift or persistent error | Sustained command, integral contribution, mixer limits and disturbances | Check repeated steady intervals. |
| Noisy D-term | D power, gyro stage, spectral peak persistence and RPM coverage | Inspect vibration source and filtering trade-off. |
| Off-axis motion | Secondary command energy versus measured cross-axis response | Route to Coach or drone checks when distinguishable. |

Open **View evidence** at the representative or worst occurrence, with synchronized traces, units, context before and after, and a return path. Allow exclusion with a reason. Recalculate affected counts and advice. If two explanations remain plausible, show both and request a discriminating observation.

### F05 · Adaptive numeric advice

Use the existing **Settings** families. Keep the current value, proposed interval or single test value, signed change, units, confidence label, evidence, expected benefit, downside, rollback value and next-flight measurement together. Make the first action readable without opening Expert mode.

| State | Entry rule | User action |
| --- | --- | --- |
| Blocked | Unknown setting, invalid units, inactive stage, incompatible build, unresolved conflict or hard constraint | Explain the missing prerequisite. |
| Hold | Evidence supports the current setting or points to a different first action | Keep the current value and inspect the finding. |
| Exploratory · low confidence | Valid parameter and plausible direction with limited evidence | Show a bounded trial and caveats, even on one usable flight. |
| Supported · medium confidence | Repeated comparable evidence, stable direction and explicit rule qualification for this context | Show a bounded trial with the supporting event count. |
| Personally validated | Independent matched validation confirms the tested value for this hardware revision and objective | Show the observed result, tested value and applicability limits. |

Confidence is categorical. Reserve validation for measured settings. Interpolated values remain trials. A single flight cannot validate a change. Retain the existing distinction between hypotheses and qualified proposals in machine-readable outputs.

**Parameter-specific decisions**

- P uses aligned tracking error, overshoot and stability checks. I requires sustained evidence with available motor authority. D and D Max use rebound, active D behavior, noise and motor effort. Feedforward uses onset delay, aligned error and command shape. TPA requires repeatable throttle-localized evidence and the actual attenuation mode.
- For gyro and D-term filters, identify the contributing band and stage, estimate the attenuation and delay trade-off and check every affected axis. Respect dynamic minimum/maximum ordering, disabled sentinels, Nyquist limits and linked settings. Indicate where the existing static PT replay is applicable. Never infer motor temperature from a log without a temperature channel.
- Prefer one independently adjustable parameter per trial. Show coupled controls and effective values. Block an isolated change if the selected interface would also modify unmodeled settings. Resolve conflicting shared ranges by intersection. An empty intersection yields a conflict with both reasons.
- **Prepare next flight** stores objective, baseline, proposed value, measurement, adverse indicators and comparison conditions. **Before / After** checks the actual logged change and reports improved, unchanged within variation, degraded, mixed or inconclusive. Preserve low-confidence labels in reports. No automatic flight-controller writes.

### F06 · Personal calibration and history

Extend [personal calibration](GUIDE.md#personal-calibration) with automatic discovery of eligible files and explicit confirmation of matches. Require a confirmed drone revision, compatible firmware and rates, known chronological order for trends and a single isolated change for attribution. Show rejection reasons. Keep descriptive comparisons when attribution fails.

Preserve the held-out reference, independent A/A, calibration A/B and validation A/B pairs, at least seven separate files and the existing default of five matched maneuvers per axis per pair. Shared filters need all affected axes. See [uncertainty rules](#73-uncertainty-and-trial-decisions) for the separate confidence interval threshold. Never reuse a file across roles. Use A/A variation as the minimum useful effect. Flag regressions on secondary metrics. A hardware change, corrected event or profile reassignment invalidates affected results and explains why.

### F07 · Drone Health

Pin a healthy flight per hardware revision. Compare matched throttle or RPM bins with the same sensor stage, sample bandwidth and spectral normalization. Show frequency, change in band power in dB, persistence, coverage and trend. Mark the reference as incomparable after incompatible changes.

Distinguish fixed-frequency peaks, moving motor orders, transient impacts and ambiguous cases. Identify a candidate motor only when distinct RPM trajectories support attribution. Equal speeds or inconsistent telemetry must suppress individual identification. Link a new persistent peak to pre/post-repair evidence and a maintenance note. A vibration alone cannot establish component failure.

### F08 · Flight Coach

Add a guided **Flight Coach** page reachable from Overview. Show a chronological list, figure type, direction, confidence, time, duration and review state. Selecting a row opens the recorded command, setpoint, gyro, throttle, stop and settling interval. Permit keyboard navigation, confirm, relabel, exclude, undo and add a missed figure.

- Core classes are single left/right rolls and front/back flips. Keep double rotations, half rolls, yaw spins, snap rolls and punch-outs behind separate class qualification. A double and its constituent singles cannot count twice.
- Separate command, drone response and pilot intent. Show signed rotation, angular error against the confirmed target, off-axis energy, speed variation, return timing, counter-command, settling and throttle timing. Display unavailable metrics with a reason. Avoid an overall skill score until calibrated.
- Compare attempts by class, direction, drone revision, rates and comparable entry conditions. Overlay a selected attempt against the median and a user-selected reference. Preserve original elapsed times alongside normalized progress.
- Offer one practice cue when at least five confirmed comparable attempts exhibit a repeatable pattern above measurement uncertainty. Show dispersion and sample count. Suppress technique advice for uncertain intent, saturation, missing RC evidence or an unresolved drone fault. Allow intentional freestyle variations to be excluded from practice.
- Track confirmed attempts across sessions. Require adequate samples on both sides for left/right asymmetry. Separate trends after rate changes. A pilot can disable coaching without disabling analysis.

### F09 · Navigation, accessibility and sharing

Keep Overview, Diagnostics, Settings and Before / After. Add a compact list of up to three distinct actions with one highlighted next step. Preserve session, axis, interval and origin when switching modes. Support bookmarks, configuration differences, plain-language parameter help and PNG/SVG plot export. Every status must have text independent of color.

Extend the offline HTML report with scope, exclusions, evidence, uncertainty, trial outcome, health and optional Coach sections. Provide an anonymized preview using an allowlist. Omit file paths, identifiers, GPS, exact dates, free text and embedded metadata. Escape untrusted log content. Exports must work offline with no remote assets.

### F10 · Optional features

**Rates** — For a known rate model, display stick utilization, central sensitivity, maximum commanded speed, corrections and directional asymmetry. Preview the current and proposed response curves at identical stick positions. Ask for the pilot's objective. Suppress numeric trials for unsupported transformations or insufficient stick coverage. Keep rates trials separate from PID experiments.

**INAV multirotor preview** — Identify firmware and vehicle type before resolving fields. Validate `axisRate`, `gyroADC`, modes, axis signs and scale against [INAV sources](https://github.com/iNavFlight/inav/tree/master/src/main/blackbox) and [INAV Explorer](https://github.com/iNavFlight/blackbox-log-viewer). Enable only verified plots, spectra and measurements. Label the preview throughout. Block Betaflight rules, numeric tuning, navigation advice and fixed-wing coaching. Unknown vehicle types get a clear limitation notice.

## 3. Technical architecture

### 3.1 Boundaries

Keep Python 3.14, NumPy, PyArrow, SQLite, PySide6 and the bundled Orangebox decoder. Extend the existing package incrementally. The names below describe proposed responsibilities and interfaces. Avoid a second import pipeline or a parallel Advisor.

```text
BBL / BFL -> importer -> decoder -> firmware adapter -> capability report
                           |                  |
                      Arrow cache       session catalog
                           |                  |
                    trace selection + continuity + reviewed events
                                      |
                 +--------------------+--------------------+
                 |                    |                    |
            spectra / tracking    rotation analysis    motor orders
                 |                    |                    |
            diagnosis <--------- shared evidence --------> health
                 |                    |
            tuning policy        coach policy
                 |                    |
            trial history        reviewed attempts
                 +--------------------+
                        result snapshots
                 desktop / CLI / offline exports
```

| Package under [src/pid_tune](src/pid_tune) | Change | Boundary |
| --- | --- | --- |
| `blackbox/` | Extend headers, firmware and settings with a profile registry and field adapters | Preserve raw values and reasons for unknown mappings. No UI or advice. |
| `importer.py`, `storage/` | Add a durable workspace catalog beside existing profiles, reviews and replaceable cache | Transactions, migrations, digests and cache invalidation. |
| `analysis/` | Extend continuity, regimes, events, response, noise, filtering and health. Add shared spectral estimators and rotations. | Numeric results with units, evidence and quality flags. No translated policy decisions. |
| `advisor/` | Extend snapshot, hypotheses, uncertainty, robustness, synthesis, personal calibration and verification | One setting policy for all consumers. Reuse 1.1 rule and conflict checks. |
| Proposed `coach/` | Classify attempts, aggregate confirmed groups and select practice cues | Consume normalized traces and findings. Never write tuning proposals. |
| `desktop/`, `cli.py`, `storage/exports.py` | Present versioned results and dispatch user actions | No independent calculation of thresholds or confidence. |
| `i18n.py`, `locales/` | Localize explanations, chart labels, help and exports | Keep identifiers, JSON keys and units stable. |

### 3.2 Data contracts

Use immutable typed records internally and versioned JSON projections at the CLI boundary. Keep 1.1 keys and meanings. Add optional sections under a versioned extension. Use null plus a reason for missing values. Reject non-finite numeric payloads. Time ranges use session-relative microseconds with an inclusive start and exclusive end. Preserve raw timestamps for traceability.

| Record | Minimum contents |
| --- | --- |
| SessionRef | SHA-256, byte offset, firmware revision, profile ID and hardware revision when confirmed |
| Capability | Feature ID, status, verified channels, missing prerequisites, reason codes, mapping version |
| Interval | SessionRef, bounds, axis, regime tags, exclusion flags, event ID and review revision |
| Estimate | Metric, value, unit, estimator version, support counts, band or interval, uncertainty method and bounds |
| Finding | Stable ID, symptom, context, alternative causes, evidence IDs, counterevidence, severity and next action |
| Trial | Parameter, current value, bounds, increment, state, rule ID, objective, adverse checks, baseline and verification IDs |
| Attempt | Bounds, class, direction, confidence, metrics, detector version, review history and confirmed target |
| ResultSnapshot | Schema and algorithm versions, input fingerprints, scope, capability report, findings, trials and attempts |

A finding links to concrete evidence even after locale changes. A changed detector leaves prior reviews auditable. Ambiguous remapping requests confirmation. Derived metrics cannot silently inherit a stale manual decision.

### 3.3 Numerical pipeline

1. **Normalize.** Convert verified physical units once. Inspect sample deltas, clipping and dropped frames before spectral processing. Reject discontinuous windows. Resample only within valid intervals using documented anti-alias filtering when downsampling. Record the effective rate.
2. **Estimate spectra.** Keep 1.1 Welch as a reference. Select window length by required frequency resolution and stationary duration. Initial experiments use 0.125, 0.5 and 1 second windows with 50% overlap. Normalize by window energy and sample rate. Retain the actual bin spacing, valid bandwidth and support. Zero padding cannot increase physical resolution.
3. **Cross-check.** Benchmark multitaper DPSS with initial time-bandwidth product 3 and five tapers against Welch on matched intervals. Evaluate leakage, variance, CPU and package size. Use a tested implementation, with a dependency and packaging decision in E. Keep Welch available if the optional estimator fails qualification.
4. **Estimate response.** With command x and gyro y, use the averaged cross-spectrum conj(X)Y divided by command power. Compute magnitude-squared coherence from the same windows. Reject weak excitation and unreliable bins. Fit unwrapped phase against angular frequency over contiguous coherent bands. Report negative slope as local group delay, with fit residual and band. This measures closed-loop tracking. It cannot identify the plant or a causal PID effect by itself.
5. **Quantify variation.** Resample complete maneuvers within a flight and independent files or pairs across flights. Retain the sampling unit and deterministic seed. Avoid counting overlapping windows or three axes as independent trials. Show medians and dispersion when interval support is inadequate. Test sensitivity to removing the dominant event or file.
6. **Diagnose.** Align inputs before comparing errors. Match on direction, command amplitude, duration, pre-stop shape, throttle and hardware. Reuse [1.1 matching tolerances](GUIDE.md#before--after) initially. Never match on the outcome. Keep disagreement between time, frequency and CHIRP estimates visible.
7. **Choose a trial.** Apply capability and active-setting checks first. Compare effect size with same-setting variation. Select a direction only from an applicable rule. Map severity bands to parameter-specific tested increments. Intersect firmware limits, rule bounds and shared-axis constraints, then round inward to legal steps. Reject empty, contradictory or unchanged results. Without calibrated magnitude, retain a clearly labeled conservative exploratory step. Never extrapolate a personal effect outside observed support.

Store trial thresholds, units, rationale, supported profiles and calibration corpus version with each rule. Freeze the initial thresholds before held-out evaluation. A method that improves precision by refusing almost all flights must report that loss of coverage.

### 3.4 Rotation detection and attribution

Start with the exploratory search on free-flight intervals. It used absolute roll or pitch command above 80 °/s for 0.18–1.6 s, same-sign commanded and measured integrated angles of 300–420° and less than 30° net secondary rotation per axis. These are starting parameters for experimentation. They do not define ground truth.

Extend onset and release with hysteresis and rate-aware thresholds. Integrate time-stamped body rates using normalized incremental quaternions. Preserve signed accumulated rotation since a full turn can end at its initial orientation. Measure secondary energy as well as net angle to detect canceling movements. Resolve overlapping candidates with a deterministic class ranking and allow unclassified events.

Compare normalized RC input, rate-model setpoint and gyro through onset, release and settling. A repeated extra command before the response may support a practice cue. A stable command followed by rebound goes to diagnosis. Unknown timing, RC processing, conflicting signs or mixed causes produce an ambiguous result. Review labels remain local and separate from predictions.

### 3.5 Persistence, execution and migration

- Store workspace membership, source locations, active selection, bookmarks and reference links in a versioned SQLite catalog independent of disposable Arrow files. Reuse profile revisions and append-only reviews. Import 1.1 reference preferences idempotently. Never infer previously open rows from every cached file.
- Run schema migrations transactionally with backup and rollback. On an unsupported newer schema, disable writes and preserve the original. Test an interrupted upgrade, duplicate open, missing source and cache eviction.
- Cache derived results by session digest and offset, decoder and mapping versions, analysis version, selection, parameters, hardware revision, reviews and relevant comparison inputs. Locale changes affect rendering only. Invalidate dependent results after edits.
- Reuse the Advisor snapshot's cancellation and progress hooks. Run heavy tasks outside the Qt UI thread with per-worker database connections, bounded queues and lazy Arrow column reads. Cancel between windows and resampling batches. Match results to request IDs. Discard stale completions after switching sessions. Publish only complete derived snapshots atomically.
- Default to local processing. No telemetry, online service or external decoder dependency. Store no raw log copies in the workspace catalog. Export only on explicit request.

## 4. Validation and release gates

The following targets are proposed engineering criteria. Record measurements and justify changes before releasing a claim. No benchmark or accuracy target in this section has been demonstrated by the exploratory replay.

### 4.1 Evaluation protocol

Maintain a manifest with source permission, digest, session, hardware revision, firmware, channel coverage, pilot pseudonym where available, expected behavior, annotation provenance and split. Keep development, calibration and final evaluation files separate. Group duplicates, sessions from the same file and related captures together. Hold out entire pilots and drones for generalization claims. If identity is unknown, limit claims to the tested corpus.

| Gate | Required test and decision |
| --- | --- |
| G1 · Import | Replay all baseline files, explain every changed count and preserve recoverable sessions. Compare timestamps, signs, units, modes and settings against reviewed fixtures for each new build. Unverified capabilities remain limited. |
| G2 · DSP | Synthetic tones, chirps, delayed signals, known filters, colored noise, jitter, gaps, clipping and zero excitation. On clean fixtures recover peaks within one resolvable bin and pure delay within one sample in the tested coherent band. Reject unsupported estimates. Compare with 1.1 on identical real intervals. |
| G3 · Advice | Test missing settings, inactive stages, conflicting axes, rounding, saturation and incompatible profiles. Require zero invalid numeric outputs and zero promotions from exploratory to validated without independent evidence. Report coverage, reversals, adverse changes and inconclusive trials by parameter. |
| G4 · Personal evidence | Verify file disjointness and frozen matching criteria. Replay A/A, isolated A/B and deliberately confounded changes. A confounded comparison cannot qualify a parameter. Publish effect sizes and adverse measures on held-out files. |
| G5 · Health | Simulate stationary peaks, moving orders and crossing motor speeds. Withhold attribution on ambiguity. Review actual before/after maintenance examples before claiming component-specific detection. |
| G6 · Coach | Independently label complete flights including negative intervals and ambiguous freestyle. Resolve disagreements before scoring. Match once per class and direction with temporal intersection over union of at least 0.5. Target at least 90% precision and 70% recall separately for single rolls and flips, with at least 50 labeled positives per class across three pilots and three drones in evaluation. Report confidence intervals, false positives per minute and abstentions. Unqualified classes stay experimental with automatic cues disabled. |
| G7 · UX and privacy | Exercise all four journeys, empty and partial states, keyboard navigation, narrow layouts and high DPI. Check English and all ten catalogs, plural forms, units, clipping, offline help and reports. Scan anonymized exports for seeded identifiers and coordinates. |
| G8 · Performance | Compare cold import, warm reopen, analysis and peak memory on fixed small, long and multi-session fixtures against 1.1 on the same hosts. Target at most 15% regression on unchanged paths, visible cancellation within one second and no full batch retained in RAM. Measure optional analyses separately. |
| G9 · Distribution | Run tests and packaged smoke checks on Linux x86-64 and Windows x64 without Python, network or external decoders. Exercise upgrade, import, persistence, advice, Coach, comparison and export. Verify checksums against staged artifacts and repeat the check after publication. |

Use the [FF series](data/reference/audit-bbl-ae.csv) to test whether raw lag and aligned error remain distinguishable. Use the I series to exercise integral-related checks. Review CHIRP and ordinary flight separately. Existing logs cannot establish the effect of an unflown setting. Collect repeat flights with one isolated change, repeated baselines, healthy and repaired hardware, verified 2026 builds, INAV multirotors and synchronized pilot labels.

### 4.2 Definition of done for every lot

Deliver its user-visible path and degraded states, automated tests, a reproducible fixture or synthetic generator, evidence of the stated exit check and updated offline help. Localize new strings immediately under the [contribution rules](CONTRIBUTING.md). Record the input manifest, code revision, environment, parameters, counts, failures and limitations. A deferred method must be disabled consistently in the desktop, CLI and reports.

## 5. Development plan

Lot order expresses delivery milestones. Dependencies allow independent tracks to proceed as soon as their inputs exist. Begin collecting labeled flights in A. A missing optional corpus must never delay the core release. The [lot checklist](#8-lot-acceptance-checklist) is part of each exit check.

| Lot | Priority | Depends on | Deliverable and requirements | Exit check |
| --- | --- | --- | --- | --- |
| 1.2-A | P0 | 1.1 | Freeze baseline, manifest and benchmarks. Introduce firmware profiles and qualify available Betaflight builds. F02 | G1 replay report, build matrix, explicit unknown-build behavior and data acquisition list. |
| 1.2-B | P1 | A | Persistent My flights, folder import, relink, filtering, profile and reference restoration. F01 | Restart with renamed, duplicate, missing and corrupt files. Recover interrupted migration without losing notes. |
| 1.2-C | P0 | A | Recording quality matrix, actionable explanations and next-flight checklist. F02 | Remove each prerequisite independently. Verify only dependent features change state. |
| 1.2-D | P0 | A, C | Shared intervals, saturation masks, regime coverage and exclusions. F03 | Annotated boundaries verified. No interval crosses a gap, mode change or CHIRP boundary. |
| 1.2-E | P0 | D | Multiresolution Welch, phase delay and DPSS benchmark. F03–F04 | G2 results and estimator decision including distribution cost. |
| 1.2-F | P0 | D, E | Maneuver uncertainty, file-level sensitivity and evidence records. F03–F05 | Reproducible resampling. Duplicating overlapping windows cannot increase independent support. |
| 1.2-G | P0 | F | Ranked diagnoses, contradictory evidence and trace navigation. F04 | Test lag, rebound, clipping, noisy D and ambiguous input. Review exclusions and recompute. |
| 1.2-H | P0 | G | Adaptive P, I, D, D Max, feedforward and TPA trials. F05 | G3 rule matrix and FF/I replay. Verify low-confidence visibility and logged rollback values. |
| 1.2-I | P0 | G, H | Adaptive gyro and D-term filtering, stage constraints and linked controls. F05 | G3 shared-axis conflicts, unavailable input, dynamic limits and static replay checks. |
| 1.2-J | P1 | B, E, G | Healthy reference, matched vibration trends and maintenance evidence. F07 | G5 stationary versus moving peaks, hardware revision change and ambiguous RPM cases. |
| 1.2-K | P1 | B, F, H, I | Personal history, candidate pairs, trial verification and invalidation. F06 | G4 full independent case, rejected confounders and review correction replay. |
| 1.2-L | P1 | D | Rotation candidate extraction, class resolution and annotation protocol. F08 | Reproduce or explain exploratory counts. Freeze detector and evaluation split before G6. |
| 1.2-M | P1 | F, G, L | Gesture metrics, command/response attribution and cue eligibility. F08 | Synthetic late release, gyro rebound and mixed cases route correctly. Missing RC suppresses cues. |
| 1.2-N | P1 | B, L, M | Flight Coach list, traces, keyboard review, correction and undo. F08 | Confirm, relabel, exclude and restore after restart. Check class qualification with G6. |
| 1.2-O | P1 | N | Attempt overlays, comparable groups, asymmetry and progression. F08 | Verify five-attempt threshold, separate rate revisions and update summaries after review. |
| 1.2-P | P2 | M, O | Stick utilization and rate curve preview. F10 | Match reviewed rate-model fixtures and reject unsupported transformations. |
| 1.2-Q | P2 | A, C, D | INAV multirotor adapter and capability-limited preview. F10 | G1 independent decoder comparison on real logs. No Betaflight advice or aircraft misclassification. |
| 1.2-R | P1 | B, C, G | Three actions, bookmarks, configuration diff, contextual help, plot and anonymized exports. F01, F09 | G7 journey and privacy checks. Include later modules as they become available. |
| 1.2-S | P0 | A–O, R within approved scope | Freeze included features, rerun corpus, localization, migration and performance tests. Include P/Q only if qualified. | Signed-off G1–G8 matrix, known limitations, reproducible benchmark and regression report. |
| 1.2-T | P0 | S | Version metadata, English release notes, guide, standalone artifacts and SHA-256 manifest. | G9 native smoke tests, clean upgrade and release checklist before publication. |

### Delivery milestones

1. **Foundation — A to D.** Demonstrate a restored multi-flight workspace and explain exactly which analyses each session permits. Establish version and data coverage.
2. **Advisor preview — E to I.** Demonstrate an ordinary flight from symptom to bounded experiment. Review conflicting evidence and an unsupported case before enabling each rule.
3. **Personal evidence and Coach — J to O.** Run J and K alongside the Coach track. L can start immediately after D. Demonstrate a verified trial, a maintenance comparison and a reviewed practice session.
4. **Integration and release — R to T.** Start R after G. Decide P and Q independently before S. Publish accepted scope, disabled classes, supported firmware builds and remaining limitations. See the [release record](#9-release-evidence).

### Release decisions

The proposed core scope is A–O and R–T. If the labeled set is too small, ship manual review and explicitly experimental candidates only after scope review. If no independent tuning data exists for a parameter, keep its exploratory pathway and disclose the gap. If DPSS adds unacceptable distribution cost or fails to improve repeatability, retain multiresolution Welch. Keep INAV disabled until representative real logs pass the adapter gate.

## 6. Deferred work

| Candidate | Revisit when |
| --- | --- |
| DVR synchronization and complex freestyle classification | Labeled synchronized video and time-drift fixtures are available. |
| Battery efficiency and apparent resistance | Calibrated voltage/current samples and battery identity are reliable. |
| Challenges and long-term skill scores | Figure recognition and practice metrics have independent validation. |
| Wavelets, partial coherence and multiaxis identification | A reproducible failure of the simpler approach justifies the extra complexity. |
| Full closed-loop simulation and predictive autotuning | Independent input excitation and prospective tests can validate predicted changes. |
| INAV tuning, fixed wing, Rotorflight and EmuFlight | Platform-specific control semantics and representative datasets are available. |
| PX4 and ArduPilot | Separate format adapters, vehicle models and maintainers are planned. |
| Online update checks | A separate opt-in design preserves the offline default. |

## 7. Operational specification

Sections 7–9 define the acceptance contract for sections 1–5. **Baseline** identifies existing behavior to preserve. **Candidate** identifies a proposed setting to evaluate on development data. **Gate** identifies a condition that must pass before exposing a claim. A candidate threshold has no authority to override an existing blocker. Freeze accepted changes with their evidence and version before final evaluation.

### 7.1 Session lifecycle and user decisions

| Event | Required behavior | Persistent effect |
| --- | --- | --- |
| First launch after upgrade | Restore known profile and reference preferences. Explain how to populate My flights. | Preserve 1.1 reviews, pairs, notes and language. |
| Import starts | Keep prior results usable. Show files discovered, processed, failed and remaining once enumeration ends. | Add only committed sessions. Cancel leaves earlier successes available. |
| Multiple usable sessions | Keep 1.1 guided selection, favoring valid clock and free Acro, then clean decoding. Break ties in import order. | Remember the active session separately from the reference. |
| Same content at a new path | Refresh the existing row and deduplicate by digest and offset. | Retain bookmarks and all review revisions. |
| Source replaced in place | Offer a new import and keep the original row unresolved. | Never bind prior calibration to the replacement. |
| Original unavailable | Show cached status and last verified identity. Offer relinking by digest. | A cache miss leaves the row and notes intact. |
| User edits hardware or exclusions | Preview affected comparisons, attempts, trials and reports. Mark old results stale until recomputed. | Retain old evidence with its original revision for audit. |
| User removes a reference | Ask whether to forget its reference role. Explain effects on open comparisons. | No implicit promotion of another flight to a healthy baseline. |
| Analysis cancelled or failed | Return to the last complete compatible result with its scope and timestamp, or show retry. | No incomplete result enters history or a report. |
| Storage full or read-only | Explain what failed to save. Keep previously committed data readable. | Roll back the failed write. A retry must be idempotent. |

A comparison reference, a healthy vibration baseline and a held-out calibration file are separate roles. Display them independently. Assignment to one role never implies the others. Never treat a repeated import as an independent flight.

**Recording checklist.** For each unavailable measurement show the affected feature, observed field or missing header, expected unit, eligible seconds, reason and next action. Use distinct codes for unsupported firmware, absent channel, invalid scale, clock break, insufficient duration, low excitation, missing motor poles and unsupported vehicle. On reimport show resolved, still missing and newly unavailable checks. Do not prescribe a firmware option when its mapping is unknown.

### 7.2 Numerical definitions and fallback behavior

**Baseline.** Keep [continuity](src/pid_tune/analysis/continuity.py), [response](src/pid_tune/analysis/response.py) and [release](src/pid_tune/analysis/release.py) as versioned comparison paths. A missing metric is unavailable, never zero. Record the full measurement scope and every rejection count.

| Metric | Definition and units | Required edge case |
| --- | --- | --- |
| Coverage | Duration of the union of eligible intervals divided by selected duration. Also show both durations in seconds. | Empty selection has undefined coverage. Overlapping tags cannot exceed 100% combined. |
| Tracking RMS | Square root of mean squared setpoint minus gyro on common valid samples, in °/s. For irregular samples weight by elapsed time. | Compare raw and aligned RMS on the same surviving support. No wraparound or gap interpolation. |
| Delay | Positive delay means the gyro follows the command. Compare command at t with gyro at t + delay. Report ms, band or event bounds and method. | Reject ambiguous correlation maxima. Keep signed lead visible. |
| Stop timing | Align on command entry to neutral. Retain the 150 ms comparison window and 250 ms full diagnostic window. | Never pool different horizons. Record incomplete stops separately. |
| Release | Unique downward crossings of 80%, 50% and 20% of the direction-normalized peak after the peak. Interpolate within adjacent samples. | Multiple crossings or a missing endpoint suppress the affected estimate. |
| Band power | Sum one-sided PSD times bin width over common supported frequencies. Report squared signal units and band limits. | No comparison across different stages without an explicit equivalent calibration. |
| Relative vibration | 10 log10 of trial power divided by reference power in the same band. | Zero, negative or below-floor reference power suppresses the ratio. |
| Motor order | Mechanical Hz equals raw eRPM times profile scale divided by 60 and pole pairs. Compare orders 1–3 below Nyquist. | Missing scale, invalid poles, overlapping trajectories or telemetry loss forbid unique motor attribution. |

**Baseline spectral eligibility.** Preserve the reference Hann estimator with 50% overlap, maximum half-sample accumulated grid error and at least 12 windows. A bin needs input power at least the greater of 1e-12 and 1e-5 times peak input PSD, coherence at least 0.8 and three out of four time-block votes. A voting block needs two windows, sufficient input power, coherence at least 0.7 and complex transfer deviation at most 15% of global magnitude. Retain all original Wiener checks, including positive DC, continuous support through 80 Hz, plateau, rise-time resolution, regularization sensitivity and block dispersion.

**Candidate multiresolution policy.** Evaluate each duration separately on identical valid samples. Prefer the longest eligible window resolving the target feature for stationary peaks and the shortest that resolves it for localized transients. Record chosen resolution, taper bandwidth, sample count, accepted bins and coverage. If eligible methods disagree beyond the repeatability bound, flag disagreement. Never join disjoint accepted bands to reconstruct a step. A valid local band may still supply a local delay when a full step fails.

**Candidate regime policy.** Use verified normalized mixer throttle with initial bins [0,30), [30,70) and [70,100] percent for descriptive views. Keep existing comparison bins and the actual firmware breakpoint for TPA. Label unknown throttle separately. Evaluate fixed versus moving peaks across distinct speed bins with common coverage. Report frequency residuals against a constant-frequency fit and each eligible motor order. If the speed change cannot separate predictions by more than spectral resolution, return ambiguous.

### 7.3 Uncertainty and trial decisions

**Baseline.** Keep [the existing uncertainty calculation](src/pid_tune/advisor/uncertainty.py) reproducible. Sort independent units by identity, resample all metric coordinates together, use seed 11027 and 10,000 draws, and take inverted-CDF 2.5% and 97.5% quantiles of the median. Require eight independent pairs per column or eight comparable repeat files excluding the active flight. Show the median alone for inadequate counts or coincident bounds. Seven files can document a minimal calibration case but cannot establish a multi-pair interval.

**Candidate within-flight summary.** Cluster overlapping detections into one physical maneuver before resampling. Use one contribution per cluster. Show median, interquartile range and sample count. Label this as within-flight dispersion. The independent file count remains one.

**Gate for every trial.** Apply these checks in order and retain all failure codes.

1. Resolve exact parameter key, firmware profile, unit, enabled state, recorded value, legal ticks, linked settings and applicable axes. Reject unknown or contradictory mappings.
2. Check input quality, clipping, priority mechanical alerts and competing diagnoses. Block only affected trials. Preserve other independent options. If no meaningful fault remains, return Hold.
3. Evaluate the rule's primary metric and counterevidence. Compare the direction with the result after removing the dominant event or file. A reversal prevents promotion. An unresolved opposite recommendation blocks the trial.
4. Calculate the intersection of legal, rule and axis-specific intervals. Round the lower bound up and upper bound down to valid ticks. Exclude the current tick, disabled values and changes in the opposite direction. Keep disjoint alternatives separate. Select the nearest remaining tick for the first experiment unless a validated tested value is explicitly chosen.
5. Present absolute target, signed delta, endpoints, scope, supporting count, caveat and original value. Never silently convert a low-confidence hypothesis into a qualified entry in `plan.synthesis.proposals`.
6. Persist the accepted experiment as **Planned**. A later log becomes **Matched** only after verifying profile, parameter and effective configuration. Changed linked settings, extra modifications or unmatched conditions give **Inconclusive** with reasons. The user can archive or abandon a plan without recording a result.

| Family | Primary verification | Required counterchecks |
| --- | --- | --- |
| P | Existing error RMS plus matched aligned error | Rebound, lag, noise, motor margin |
| I | Return after throttle change and sustained residual | Saturation, integral limits, comparable throttle excursion |
| D and D Max | Rebound at the same horizon | D power, active D range, motor effort and D Max ordering |
| Feedforward | Attack error by direction and command slope | Leading response, overshoot, radio shaping, motor margin |
| Static and dynamic LPF | Band power at the observed stage | All axes, estimated delay, active cutoff and high-throttle support for dynamic ceilings |
| TPA | Matched differences above and below the recorded breakpoint | Mode, existing attenuation, low TPA, mechanical peaks and clipping |

**Personal verdict.** Keep the 1.1 scope of personal calibration for P, D, D Max and supported static PT filters until other families have separately qualified protocols. Orient each difference so positive means better. For each metric use the largest absolute matched A/A difference as the baseline tolerance. A useful improvement exceeds that tolerance in every calibration and validation pair on each required axis. Equality stays within variation. An adverse guard beyond its tolerance prevents validation. Report **Mixed** for both benefit and harm, **Degraded** for harm alone, **Unchanged** for effects within tolerance and **Inconclusive** for missing evidence or inconsistent effects. A reproduced outcome alone does not register a global firmware rule.

**Test vectors with artificial values.** Shared intervals [115,119], [117,120] and [116,118] Hz with a current value of 120 Hz yield [117,118] Hz and a first trial of 118 Hz. Replacing the third interval with [110,114] gives a conflict. An observed A/A tolerance of 2 °/s and improvements of 3 and 2 °/s do not establish a reproduced gain.


### 7.4 Figure detection, review and practice

**Annotation protocol.** Label the full session timeline, including periods with no figures. Two reviewers independently mark onset, release, completion, class, direction, confidence and whether intent is known. A third review resolves differences before evaluation. Keep uncertain intervals in a separate audit set and publish their duration. Annotators must not see detector predictions during ground-truth labeling. Keep any synchronized video private unless redistribution is authorized.

**Candidate measurements**

| Indicator | Calculation | Interpretation limit |
| --- | --- | --- |
| Rotation | Trapezoidal integral of signed dominant-axis rate in seconds for both setpoint and gyro, plus orientation change from three-axis integration | For mixed-axis motion, report the path separately. A net quaternion alone loses complete turns. |
| Angular accuracy | Direction-normalized accumulated rotation minus confirmed target in degrees, without modulo reduction | No accuracy score for an unknown target. A 374° single roll has +14° error. |
| Axis purity | 100 times integrated squared dominant rate divided by total integrated squared rate on all axes | Report command and gyro separately. Undefined for zero energy. |
| Speed regularity | Median absolute deviation of dominant rate divided by absolute median rate over the central 20–80% of directed rotation | Require a monotone central passage and nonzero denominator. |
| Stop correction | Count distinct opposite commands after release and integrate their absolute rate until settling | Exclude the next intentional maneuver. Never classify gyro rebound alone as a stick correction. |
| Settling | First sustained return of gyro error into a recorded tolerance band after command release | State band, dwell and observation horizon. Truncation yields unavailable. |
| Throttle timing | Signed time from rotation onset and release to the measured throttle extrema | Report ties and unknown mixer scale. Do not prescribe a universal throttle profile. |
| Repeatability | Median and interquartile range per matched group, plus signed difference between direction medians | Retain sample count per side. No asymmetry cue below five confirmed attempts on either side. |

**Candidate extraction.** Use two thresholds for onset and release, with a lower release threshold. Calibrate them jointly with minimum dwell, stop tolerance, observation horizon and maximum merge gap in L. Record parameters in physical units. A gap or CHIRP boundary always terminates a candidate. Compare one continuous double rotation to two rotations separated by a confirmed return to neutral. Ties remain unclassified. Preserve the exact observed interval and the wider review context separately.

**Coach gate.** A cue needs a confirmed practice target, verified RC mapping, comparable rates and at least five eligible confirmed attempts. As an initial evaluation rule require the same signed deviation beyond the uncertainty band in at least 80% of those attempts and a stable median direction after leaving any one attempt out. Freeze thresholds before evaluating held-out pilots. Distinguish an observed command pattern from an inferred intention. A confirmed detection never implies confirmed pilot error.

**Scoring the detector.** Within each flight, class and direction, maximize the number of one-to-one matches above the G6 overlap threshold, then maximize summed overlap. Extra detections count as false positives. Missed labels count as false negatives, including abstentions on labeled positives. Report precision TP/(TP+FP), recall TP/(TP+FN), false positives per eligible minute and per-pilot results. A zero denominator is unavailable. Report uncertainty clustered by pilot and the number of independent pilots. Freeze the reviewed label set separately from user corrections.

### 7.5 Interfaces and compatibility

- **Firmware matrix.** Baseline Advisor support comprises Betaflight 4.3.1 (8d4f005), 4.5.1 (77d01ba3b) and the existing 2025.12.x family. Preserve legacy raw access. Record 2026.x, other 4.x, custom builds, alpha and beta fixtures individually. Each matrix row lists source revision, vehicle, mode masks, field names, signs, scaling, setting aliases, samples checked, reference tool revision, supported features and unresolved differences. A header string alone cannot unlock tuning.
- **CLI.** Preserve existing file arguments, optional decoder audit, `--advisor`, `--yaw-objective`, stdout JSON, stderr progress and exit codes 0, 1 and 130. Proposed opt-in `--coach` adds per-session predictions. It may be combined with `--advisor`. With neither switch do not compute heavy optional analyses or modify desktop workspace membership.
- **JSON.** Add `session.analysis_v12` when requested. Include `schema_version`, `scope`, `capabilities`, `findings`, `trials` and `attempts`. A section status distinguishes not requested, unavailable, completed with no matches and failed. Keep the 1.1 Advisor object available unchanged in shape. Timestamps are integers, settings use typed numbers and an explicit unit, and reason IDs are locale-independent. Render translated explanations separately.
- **Storage.** Keep unique session keys on digest and offset. Give paths a separate many-to-one relation. Index membership by workspace and session, reviews by event and revision, and trials by profile revision and parameter. Write the new review and invalidate affected summaries in one transaction. If a separate existing store prevents a joint transaction, reconcile revisions on read before displaying derived data.
- **Accessibility.** Test tab order, keyboard activation, focus restoration, screen-reader names, text alternatives to plots and status labels without color. Check 1024×768 and 1366×768 desktop layouts plus 125% and 150% scaling where available. Secondary panes may scroll. The active action, warning and units must remain accessible together.
- **Privacy.** An anonymized export uses relative time and generic flight labels. Inspect HTML text, attributes, embedded JSON, graph titles, SVG metadata, filenames and links. Exclude user-entered notes, exact coordinates, device identifiers, absolute paths and source hashes. Show which fields were omitted before writing.

## 8. Lot acceptance checklist

Each row adds a concrete fixture and observable result to the corresponding delivery milestone. Check a box only when the test result is attached to the release record. A blocked or deferred item stays unchecked and carries a reason. Contract tests must cover both the successful path and the refusal path.

| Check | Fixture and action | Observable result | Gate |
| --- | --- | --- | --- |
| [ ] 1.2-A | Replay the frozen corpus, then vary a known build ID and mode mapping independently. | Counts reconcile per session. A changed mapping cannot silently inherit Advisor access. | G1 |
| [ ] 1.2-B | Import two files with the same name, a renamed duplicate, a multi-session file and a damaged log. Cancel, resume, restart and relocate one source. | One row per distinct digest and offset, prior active flight restored, no lost notes or duplicate comparison evidence. | G1, G7 |
| [ ] 1.2-C | Remove eRPM, then setpoint, then supply a clock break. Reimport a corrected file. | Each affected feature explains its own limitation. Unaffected plots remain usable. Checklist differences are visible. | G1, G7 |
| [ ] 1.2-D | Insert a gap during a stop, CHIRP within an Acro session and overlapping throttle and rotation tags. | No cross-boundary stop or spectral window. Unique coverage never exceeds selected duration. | G2 |
| [ ] 1.2-E | At 1 kHz replay a clean 125 Hz sinusoid for PSD and a separate broadband command delayed by six samples for phase. Add a spectral gap. | Peak within one bin, delay 6 ± 1 ms on coherent support, no reconstruction across the gap. | G2 |
| [ ] 1.2-F | Compare seven and eight independent pairs with nondegenerate differences. Duplicate windows and permute file order. | No interval at seven. Reproducible interval at eight. Duplicates add no independent support. | G2, G4 |
| [ ] 1.2-G | Replay identical rebound with and without a preceding counter-command. Exclude the largest event. | Explanations and denominators reflect the input difference. Evidence links reopen the correct source interval. | G3 |
| [ ] 1.2-H | Exercise P, I, D, D Max, FF and TPA individually at a legal boundary, with missing current value and with limited valid evidence. | No out-of-domain change. Every eligible exploratory suggestion retains its label in plan, GUI, CLI and export. | G3 |
| [ ] 1.2-I | Run the three-axis intersection examples in 7.3, a disabled stage and a dynamic ceiling below its minimum. | Exact expected trial or explicit conflict. No disabled filter is activated. | G3 |
| [ ] 1.2-J | Compare equal supported bands with fourfold power, then equal motor speeds and a changed propeller revision. | Approximately +6.02 dB, no unique motor claim, incompatible reference marked. | G5 |
| [ ] 1.2-K | Reuse a calibration file as validation, then replace it with an independent file. Change a second setting and later exclude a matched stop. | Reject reused evidence, explain confounding and invalidate stale summaries. | G4 |
| [ ] 1.2-L | Replay both directions of roll and flip, a double, two singles, a coordinated turn, a truncated turn and a stationary negative interval. | Preserve direction, prevent double counting, reject incomplete events and publish class-level metrics. | G6 |
| [ ] 1.2-M | Compare a late RC release with a gyro-only rebound. Remove RC input and introduce saturation. | Gesture cue only for eligible repeated late releases. Other cases show evidence or abstention. | G6 |
| [ ] 1.2-N | Review a candidate, add a missed event, relabel, exclude, undo, restart and change detector version. | History remains inspectable. Ambiguous reassignment requires confirmation. | G6, G7 |
| [ ] 1.2-O | Compare four and five attempts per direction, then change rates and remove an attempt. | Show counts, enforce group minimum and clear stale asymmetry advice. | G6 |
| [ ] 1.2-P | Compare model outputs at center, ±25%, ±50% and full stick against a pinned reference, then remove the rate model. | Curves match declared model tolerance. Unknown mapping blocks the numeric trial. | G1, G3 |
| [ ] 1.2-Q | Load verified INAV multirotor, fixed-wing and unknown vehicle fixtures. | Preview limited to qualified capabilities. No Betaflight numeric rule fires for any fixture. | G1, G3 |
| [ ] 1.2-R | Follow an action to an event and back. Export a report containing seeded personal data and escaped markup. | State restored, at most three actions, no seeded data or active markup in anonymized output. | G7 |
| [ ] 1.2-S | Run all journeys in 11 locales, migration and cancellation tests, then compare fixed performance fixtures with 1.1. | Record results per locale, OS and fixture, with unresolved issues and release decisions. | G1–G8 |
| [ ] 1.2-T | Install both staged binaries on clean hosts, exercise offline paths, verify hashes and repeat after download. | Artifact names, versions and digests agree. Separate native Windows evidence from Wine packaging. | G9 |

## 9. Release evidence

### Required records

- **A — baseline.** Save the input manifest, exact replay command, environment and per-session ledger. Include decode status, eligible duration, exclusions, settings, hypothesis and qualified counts, candidate rotations and comparison with 1.1. Record unreadable files too.
- **D–O — method registry.** For every threshold retain its name, physical unit, valid domain, default, boundary inclusivity, calibration split, source revision, reason, fallback and test IDs. Expose active values in expert diagnostics. Unresolved parameters disable dependent claims.
- **P/Q — optional scope.** Record enabled builds or rate models, reference implementation, tolerances and failed mappings. Exercise the core app with both optional features disabled.
- **S — qualification.** Run the existing suite from the repository root with `uv run --locked --extra desktop pytest -q`. Run desktop tests in a suitable Qt environment. Add targeted synthetic, corpus and packaged checks. Save raw results, failures, exclusions and human review decisions. Existing 1.1 tests remain regression coverage.
- **T — distribution.** Record commit, lockfile digest, OS, CPU architecture, Python and Qt versions, build command, binary size, SHA-256, native launch evidence and rollback instructions. Retain a tested backup of user data for downgrade checks. Publication is a separate release action.

### Repeatable performance and translation review

Use identical hardware, power mode, build type, input digests and enabled analyses for both versions. Measure index restoration separately from full reanalysis. Run one warm-up and five measured runs per fixture and platform. Reset only disposable benchmark data before cold runs. Report median wall time, maximum resident memory, cancellation latency and all individual measurements. Compute regression as 100 × (new median / baseline median − 1). Apply the 15% budget independently to median time and peak memory for unchanged paths. Document and resolve failures before sign-off.

Review English, French, German, Spanish, Brazilian Portuguese, Russian, Polish, Italian, Simplified Chinese, Japanese and Korean. Check singular and plural counts, decimal formatting, degree symbols, negative signs, confidence wording, missing values, tooltips, HTML, plots and offline help. Capture the same empty, partial, blocked, exploratory and validated states in each language. Use synthetic examples explicitly labeled as such when a real validated case is unavailable.

### Decisions that must be closed before release

| Decision | Owner lot | Evidence required | Default if unresolved |
| --- | --- | --- | --- |
| Which additional builds are supported? | A, Q | Reviewed field and setting matrix, real logs and reference comparison | Keep limited access. |
| Which spectral estimator runs by default? | E | Leakage, variance, delay error, runtime and binary-size comparison | Keep qualified Welch path. |
| Which parameter directions and amplitudes are calibrated? | H, I, K | Rule-specific controls, independent trial results and guard checks | Retain eligible exploratory trials only. |
| Can a component be identified? | J | Distinguishable orders and maintenance confirmation | Report the vibration and uncertainty only. |
| Which figures and cues are qualified? | L–O | Held-out annotations, confusion counts, cue review and coverage | Manual review or clearly labeled experimental detection. |
| Can the release ship? | S, T | Gate results, accepted scope, documented limitations and both native smoke tests | Hold the affected feature or release according to section 1. |
