# PID Tune user guide

[README](README.md) · [Release notes](HISTORY.md) · [Guided mode](#guided-mode) · [Personal calibration](#personal-calibration) · [Expert mode](#expert-mode) · [Builds](#builds) · [Command line](#command-line)

## Guided mode

See the [release notes](HISTORY.md#11) for what changed in version 1.1.

Run `./run.sh` or `./run.sh --gui data/blackbox/chirp/8.bbl`. Guided mode opens by default. Press **Ctrl+O** or drop files into the window. Each import adds sessions to **My flights** until you close the window and activates the new flight. Importing the same session under another filename refreshes its row. Errors and the JSON report cover the latest import. Below 1,050 pixels wide, the sidebar shows icons only.

**Language.** Choose English (`en`), French (`fr`), German (`de`), Spanish (`es`), Brazilian Portuguese (`pt-BR`), Russian (`ru`), Polish (`pl`), Italian (`it`), Simplified Chinese (`zh-CN`), Japanese (`ja`), or Korean (`ko`). On first launch the app follows the system language, mapping all Portuguese and Chinese variants to the supported locales and falling back to English. Choose a language code in the top bar and restart. The cache stores `language.ini`. The built-in guide and HTML reports follow this choice.

Override it once with `./run.sh --gui --lang de`, `./run.sh --gui --lang es`, or `PIDTune.exe --lang pt-BR`. In the CLI, `./run.sh --lang en --advisor flight.bbl` selects English explanations. JSON keys stay the same.

| Page | Start here |
| --- | --- |
| Overview | Read the flight summary and open the first check. |
| Diagnostics | Review Advisor cards and measurements. |
| Settings | Choose an axis and decide whether a test is justified. |
| Before / After | Prepare a reference record or compare two usable open sessions. |

**Expert mode** shows technical tabs and sessions. Technical shortcuts such as **Alt+2** for Curves also switch modes. **Back to the guided mode** retains the session. **F1** opens shortcuts and **F2** opens the guide.

### First flight

**Explore a sample flight** loads `data/blackbox/chirp/20250907_aosmini_00.bbl`. With a standalone executable, place that directory structure beside the binary or choose a log directly. The executable contains no flight files. **How do I record a flight?** explains how to retrieve one.

Guided mode favors a valid clock and free Acro outside CHIRP, then clean decoding. Ties follow import order. Expert mode selects the first session with frames. Analysis continues across guided pages. **Overview** shows progress and caveats. **Cancel** interrupts calculation and **Rerun** starts over. If reading fails, use **Choose another log** or switch sessions in **My flights**.

### Flight summary

The **Overview** banner follows visible Advisor priorities. Open the highlighted check to reuse its measurements. Counts include axes, so one vibration across three axes can generate three checks.

Select a row for stops, tracking and throttle recovery, RPM-related vibration, low-throttle motor margin, or filtering. Each opens a check, measurement, or log details. **Your journey** links data, diagnostics, settings, and comparisons. It appears below the summary on narrow screens.

| Status meaning | Interpretation |
| --- | --- |
| Review | An observation warrants checking. |
| Review later | Another check takes priority. |
| Measured | The number describes motion without validating a setting. |
| No discrepancy | All checks on the row are available and clear across three axes. |
| Partial or unevaluated | Data is missing or some checks are hidden. |

The log quality button shows duration, rate, coverage, and warnings. Expert mode adds the timeline, axis measurements, and gyro band selection. The summary creates no overall score or extra targets.

### Diagnostics and Tuning Advisor

The selector orders visible checks by priority and axis. Overview, **Diagnostics**, and **See associated diagnosis** in Settings open the same cards. Measurements cover the active session's free Acro segments regardless of curve zoom.

- **Stops** shows one bar per complete stop. Orange marks a detected criterion. Select a bar or time to switch from the Advisor's example. Compare setpoint and gyro or motor command extremes.
- **Vibration and filtering** shows a representative RPM-related peak window. Delay and attenuation use eligible frequencies. Fractions count speed ranges or frequencies and cannot estimate failure probability.
- **Betaflight setting** reads the header. Low-confidence gains are labeled. Blocked checks link to prerequisites. **See relevant settings** selects the main parameter.

The evidence view preserves the selected stop. **Alt+7** opens detailed checks, including from an expert selection. No command goes to the drone.

### Guided settings

Choose **PID and Feedforward**, **Filters and RPM**, or **Throttle and motors**, then an axis. The selected row explains the setting, decision, and next check. For shared settings the axis selects diagnostic evidence. Expert mode retains the raw table.

- **Current** shows logged settings. A dash means missing or unusable. Dynamic Idle uses RPM.
- **Target** shows an orange **Low confidence** estimate, a green validated range, or a dash when unavailable.
- **Blocked** lists prerequisites. Use **See associated diagnosis** when available or **Prepare next flight** for the selected row.

### Before / After

Import two logs together or separately with **Ctrl+O**. For successive compatible imports, the previous flight becomes A and the new one B unless a stored reference takes precedence. Choose reference A, trial B, and an axis. If profiles cannot establish identity, verify the files before confirming the drone. Different profiles block guided comparison. Inspect setting differences for noncomparable fields.

**Compare A and B** matches free Acro stops in the same direction and throttle regime within 20% peak setpoint, 30 ms duration, and 10 throttle percentage points. Ranking uses pre-stop inputs. Excluded maneuvers and pairs stay out. Matches are selected by increasing distance without reusing stops.

- Median angular rates follow maneuver direction from 100 ms before neutral to 150 ms after. Only the plot uses 1 ms resampling.
- Cards summarize flight medians. Rebound is peak reverse rate divided by peak setpoint. Tracking error uses RMS over the following 150 ms. Settling requires at least 40 ms within ±20 °/s. The D index uses raw 100–400 Hz RMS over the 250 ms plot.
- A missing pair measurement makes its card unavailable. Relative changes are undefined for A = 0. Observed differences alone cannot establish cause.

Make B the reference to store it locally as A. **Plan a follow-up flight** uses comparison evidence and opens records with A and the selected axis. Advanced mode retains multi-flight analysis.

### Navigation, help, and references

The upper-left selector shows the confirmed profile or logged drone name. Hover for name source, file, session, and full firmware version. Switch flights, manage drones, or import files here. **My flights** includes read errors.

**Guided mode** and **?** explain the current page and next action. **Pilot’s Guide** or **F2** opens offline examples. **Expert mode** is at bottom left. **Shortcuts · F1** includes JSON export.

Reimport the reference and new flight. A file hash and session position identify renamed files. Local `explorer.ini` stores one reference per confirmed profile and one shared reference for unassigned flights. No log is copied. A stored flight with the same profile returns as A. Without profiles, preselection uses drone names. Verify and confirm each new pair. **Forget the reference** clears the preference while preserving logs, associations, and checks.

### Read stop curves

Choose **Diagnostics → Rebound candidate** and an axis. The plot starts up to 100 ms before neutral and ends with the measurement. The dashed blue setpoint and orange gyro follow maneuver direction even for negative initial rotation. Below zero indicates reversal.

- **0 ms** marks neutral. Shading highlights the first 60 ms as a visual reference only.
- An orange circle marks a candidate reverse peak. The median percentage uses reverse-to-setpoint peak ratios across all complete stops on that axis.
- **After neutral** enlarges the positive time range. Hover or use **Tab** and **←/→** to read both rates. **Esc** clears the cursor.

In **Before / After**, switch between median curves and individual pairs. Times are relative to each log. All four indicators and the summary still cover all pairs. Comparison uses 150 ms after neutral versus 250 ms for complete diagnostic stops.

### Prepare next flight

Choose a Settings row and axis, then **Prepare next flight**. Review the decision, priority checks, confidence, preflight checks, maneuvers, and follow-up measurements. Without a suggestion the plan keeps current settings. Validated gains include the range and first trial.

- **Copy Plan** includes the filename and session number. No drone settings change.
- Open records to preselect an available check and axis. A prerequisite can outrank the selected gain. Save manually.
- Use the active flight as A for this comparison only or keep both existing selections. Both routes show the chosen setting for each log below the selectors. Importing or switching sessions resets the selection to D.
- **Plan a follow-up flight** flags simultaneous changes and possible D noise increases. The stop check uses reference A.

### Export an HTML report

After analysis, use **F1** to export the standalone HTML flight summary with embedded plots. Open it offline on a phone or computer. Print or save as PDF from a browser.

- **Overview** includes active session details, caveats, priorities, and tracking limitations.
- **Diagnostics** includes the selected check and passage, the full plot without a cursor, and visible check status by axis.
- **Settings** includes all three families for the selected axis and the selected row's plan. Desktop target validation rules apply.
- **Before / After** includes the last completed comparison if the active session is A or B. The plot follows the median or individual selection. Metrics cover all pairs.

Review filenames, logged drone name, firmware, and settings before sharing. **F1 → Export report** still exports import JSON.

### Setting history

Choose an axis and row in **Settings → Setting history**. Assign logs to the same profile in **My drones** to retrieve past values. Profiles with identical names stay separate.

Dates come from logs. Zoned timestamps convert to UTC. Undated flights appear last. Verify the drone clock before assuming flight order. Select another session and **Compare settings** even without original files. When both appear in **My flights**, **Before / After** puts the selected session in A and the active one in B, preserving axis, setting, and saved reference. A value change alone cannot show improvement.

### Multi-flight trends

Import at least two flights under one profile. Choose a setting and axis, then **Setting history → Multi-flight trends**. Only open sessions from this profile count. Undated flights come last.

Each row relates the logged value to median rebound, settling, tracking error, and D noise using Before / After units and windows. Bars scale per column. A missing measurement on any retained stop suppresses its median.

- **All stops** covers usable free Acro stops. Maneuver types and counts can differ.
- **Maneuvers common to active flight** matches each flight separately to the active one under A/B criteria, without reuse within each comparison. Only active stops present in every flight remain. Changing the active flight can change results. Try A/B or another axis if no common stops remain.

Below five shared maneuvers, repeat the movements. This prompt has no statistical significance. Trends alone trigger no advice.

### Stop asymmetry

Open **Diagnostics → Compare directions** and choose **Roll**, **Pitch**, or **Yaw**. One session suffices. Signs follow Betaflight setpoint direction. Analysis covers all active free Acro regardless of zoom.

Pairs combine positive and negative stops under A/B speed, duration, and throttle limits using pre-stop inputs. Windows cannot overlap within a pair. Exclusions apply and each stop counts once. Cards show medians per direction. Differences use the median of positive minus negative within each pair. Rebound differences use percentage points. Missing values show a dash.

Curves align at neutral in maneuver direction. Choose a pair for timestamps and traces. Cards retain all pairs. Below five pairs repeat the maneuvers. Differences alone cannot establish a fault or justify PID changes.

### Propwash and throttle changes

In **Diagnostics → Propwash**, examine throttle drops and recoveries in free Acro. Transient oscillations precede sustained ones. Switching axes keeps the same event when available. One event can appear on several axes.

- Zero marks at least 20 throttle points of change in 200 ms. Shading covers the next 250 ms. Curves show setpoint and gyro in °/s and throttle in percent. Compare 20–90 Hz gyro power before, immediately after, and 250–500 ms later. Missing or irregular windows prevent conclusions.
- Background uses the 75th percentile of at least eight nonoverlapping 250 ms windows outside detected changes and manual exclusions. Throttle varies by under 10 points, averages within ±10 points of the post-change mean, and axis setpoint stays within ±40 °/s.
- Experimental detection requires post-change power of at least 25 (°/s)² and at least four times both initial power and background. Nearby changes, commands outside ±40 °/s, or pre/post setpoint power above one quarter of post-change gyro power disqualify candidates. A final-window drop of at least 50% indicates a transient. Otherwise the oscillation is sustained.
- Similar throttle cannot establish equal RPM, trajectory, or airflow. The log alone cannot confirm propwash, mechanical causes, or tuning faults. This check leaves recommendations unchanged.

### Advice linked to measurements

Select a parameter in the **Tuning Advisor** banner below diagnostics. Hover for the rationale and open the setting to review its logged value and decision.

- Transient propwash links to D, D LPF 1, and Anti-Gravity. Sustained oscillation or high background links to RPM filtering, Gyro LPF 2, and Dynamic Notch. Concurrent commands, nearby changes, or insufficient data suppress shortcuts.
- With at least one directional pair, inspect D, P, or motor limits. Repeat maneuvers before interpreting the axis difference.
- Common maneuvers in multi-flight trends link the selected setting and compare active median rebound with other flights. No common maneuvers hides the banner.

Settings carries the observation and check into the plan and HTML report. Changing row, axis, family, session, or restarting clears the context. Prerequisites, blocks, and ranges still apply. These observations validate no new targets.

### Multi-flight ranges

Open **Settings → Setting history → Multi-flight trends → Ranges** for a gain or low-pass filter. Import at least two logs assigned to one profile. Review values, differences from the active flight, shared maneuver counts, and simultaneous changes. Hover over the final column for changed parameters.

- Identical logged settings show the minimum and maximum of per-file median rebound over common maneuvers. Sessions from one file are dependent.
- An isolated value means only this parameter differs among comparable logged settings. Check undocumented hardware and missing options. The active flight is a visual reference excluded from validation.
- Static PT simulations limit added delay to 0.1 ms and attenuation loss to 0.5 dB. A validated Hz target requires controlled calibration confirmed on all three axes.
- The supplied calibration registries are empty. Local imports leave them unchanged. Repeated observations alone cannot authorize a trial.

## Personal calibration

### Collect pairs

Assign flights to the same profile in **My drones**. Choose the reference in **My flights**, then P, D, D Max, or a static PT low-pass filter in **Settings → Personal calibration**. Documenting B requires at least seven separate files including the held-out reference.

1. **Repetition A/A** uses two flights with reference settings to measure natural variation.
2. **Calibration A/B** compares a fresh baseline A with B where only the chosen logged parameter changes.
3. **Validation A/B** repeats that comparison with two other files and the same B value.

By default, each pair needs five matched maneuvers per axis, across all three axes for shared filters. Adjust the threshold before saving the first pair. Verify conditions and hardware. The wizard shows second-minus-first differences including regressions.

To resume, import the reference alongside new files and select the same session and setting. Pairs stay local. Changes to associations or exclusions may invalidate pairs. Their files remain reserved for this case. Collection triggers no automatic advice.

### Calibration summary

In **Settings → Personal calibration**, open **Calibration summary** and select an observed B. Each axis and metric is separate. A/A shows the largest absolute difference at constant settings. Both A/B columns show the range of signed differences.

- **Reproduced gain** requires every calibration and validation trial to beat the A/A benchmark in the favorable direction. Primary measures are RMS error for P, rebound for D and D Max, and D power on all axes for static filters.
- **Degradation** means at least one trial exceeds the benchmark adversely, including secondary metrics. Affected axes appear first. Only motor margin improves when higher.
- **To be completed** means a stage is missing. Add the requested pair. One A/A repeat gives a fragile baseline.

The summary cannot establish an optimum or statistical significance. Advisor targets remain unchanged.

### Influence of flights

Select B in the summary and open **Influence of flights**. Each row temporarily omits one whole pair. Select it to see which axes and measurements change conclusions. Hover to distinguish identical filenames.

- **Modified Verdict** means the overall conclusion depends on that pair. High A/A variation can mask lost motor margin. Check the summary warning.
- **Edited reading** flags a changed individual conclusion even with a stable verdict.
- **Missing step** means the omitted pair was the only one at that stage. For comparable omissions, collect two pairs per stage for this value, totaling twelve files beyond the reference.

The simulation removes no files. Retain unfavorable outcomes and verify conditions. A stable verdict alone cannot validate a setting.

### Plan the next flight from the summary

Choose the observed value and **Prepare next flight**. Review the reference, next pair, axes, minimum matches, and how to resume. **Copy Plan** saves the text to the clipboard.

The next step needs two separate files. The total counts files still needed for two pairs per stage. After one repeat and one calibration, gather two validation logs first. Eight files remain overall, including those two.

B is an observed value, not an instruction to program it. **View checks** identifies degradation, even after simulated removal, and lets you revisit completed conclusions.

### Find flights for this plan

After importing, reopen the same reference session and setting. When the summary calls for more files, choose B if available and open **Find flights for this plan**.

Review each log's possible role and rejection reasons. Verify **My drones**. Both A/A flights must match reference settings. Validation B must match the observed value. Sessions from one file cannot form a pair.

Verify selectors and click **Use this pair**. The wizard opens the appropriate stage. Check flight conditions before **Analyze and save the pair**. Matching settings cannot guarantee enough comparable maneuvers.

### Check maneuvers before saving

In **Personal calibration**, select two compatible flights and **Check maneuvers**. This optional, cancelable check covers the selected gain axis or each axis separately for a shared filter.

- **Matches / Required** compares independent stops with the case threshold. Zero means no match. A dash means calculation failed.
- **Missing** counts only the maneuver deficit. Missing measurements or motor saturation can still prevent saving.
- **Measurement checks** identifies the flight lacking motor margin, tracking error, D noise, or rebound data.

No files are reserved and the threshold stays editable. Choose **Back to the tests → Analyze and save the pair** to recalculate and save.

### Understand unmatched stops

In **Check maneuvers**, select an axis and **All stops**, **Not matched**, or **Matched**. Details show session-relative time, signed peak setpoint, duration, and average throttle over the preceding 150 ms. Numbers 1 and 2 follow the log order above.

Each pair has one row per flight, with the other stop's time on the right. The total counts pairs once. Select an unmatched stop for guidance. An incomplete response or another stop claiming the only match can prevent pairing. Noise and motor margin appear separately above.

### Compare commands before a stop

Double-click a stop or choose **Compare maneuvers**. Solid orange shows the first flight and dashed green the second. Inputs align at the stop at 0 ms. Sign indicates direction.

Matched stops open the selected pair. Choosing a different stop on the same axis temporarily switches to manual comparison without replacing saved matches.

Compare peak, duration, mean throttle, and throttle regime on the right. Similar peaks and durations can hide different releases. RMS difference measures separation between setpoint curves over the displayed 150 ms. It cannot measure drone tracking error or set a tuning threshold.

### Read the return to neutral

In **Check maneuvers → Compare maneuvers**, circles mark 50% of each setpoint's own peak. Both curves enter neutral at zero. A crossing at −65 ms occurred 65 ms before entry.

The 80% to 20% duration measures release speed. Similar durations can have different half-peak times. The summary compares them only for same-direction maneuvers. A dash indicates missing, ambiguous, or unmeasurable crossings. These input markers leave pairing unchanged and measure neither gyro delay nor PID response.

### Multi-flight confidence intervals

Open **Confidence intervals** in the calibration summary and choose B. For each axis and metric, read the median difference above its approximate 95% confidence interval. Column headings count independent pairs.

- A/A median absolute difference describes typical variation at identical settings. The verdict still uses the maximum.
- Calibration and validation retain the sign of B − A. A rebound median of −2 °/s suggests less rebound in B. An interval containing zero remains consistent with no change.
- In multi-flight ranges the observed spread includes the active flight. Median rebound uncertainty uses only other comparable files and common maneuvers. Rebound here is a percentage of setpoint.

At least **eight pairs per column** or **eight repeat files excluding the active flight** are required. A dash replaces missing or coincident bounds. Extra maneuvers within a file cannot increase these counts. Estimates leave suggestions unchanged.

### Is the gain useful?

In the calibration summary open **Useful gain**. Before recording the first validation, enter minimum meaningful improvements per measure and click **Save**. Thresholds apply across B values and all axes for filters. First validation locks them. Cases previously validated without personal thresholds retain A/A comparison alone.

Enter positive magnitudes. Use decreases in °/s for rebound or RMS error, squared D units for D power, and increases in percentage points for motor margin. A dash or zero leaves the minimum unset.

With A/A variation of 1.2 °/s and a desired rebound reduction of 2 °/s, the threshold is 2 °/s. A 2.5 °/s median reduction remains uncertain when the validation interval crosses that threshold. Check **Confidence intervals** for bounds and counts. Review each metric since improved rebound can accompany worse motor margin. No new targets result.

### Rank by objective

Assign at least two open logs to one profile. Choose an axis and setting, then open **Ranking by goal** in **Setting history → Multi-flight trends**.

1. Choose **Balanced**, **Freestyle**, **Racing**, **Cinematic**, or **Long range**. Weights below measurements show priorities. Scores use shared stops on the selected axis.
2. Inspect the highest score, measurements, and warnings. The active flight starts at zero before grouping. Points express a unitless trade-off. Zero minimum motor margin triggers low confidence. Long range cannot predict endurance.
3. Hover over a flight to see files grouped by settings. Choose another configuration and **Compare settings** for simultaneous changes. A single comparable configuration receives no rank.

The calibration summary has a separate ranking for controlled B values of one setting. Only useful gains reproduced on every required axis earn points. Double-click B to open **Useful gain**. The two scoring methods differ and neither enables Advisor proposals.

## Interpreting suggestions

### Low-confidence suggestions

In **Settings → PID and Feedforward** or **Filters and RPM**, select an orange value to read the rationale, change, and trade-offs. **Prepare next flight** retains confidence labels. Check warnings, back up your profile, and compare one change at a time. PID Tune never writes to Betaflight.

Heuristic steps have no estimated probability of success. They cover P for rebound, I for certain throttle recoveries, D for vibration without a rebound alert, and static PT low-pass filters for mechanical peaks. Frequencies are shared across axes. Orange rows are independent alternatives. Missing measurements and disabled parameters receive no invented values.

P, I, D, D Max, and Feedforward include ranges when multiple integers qualify. D Max may decrease with repeated vibration and D peaks while staying above D. For isolated movements in both directions, repeated overshoot may suggest less feedforward and persistent lag may suggest more if motor margin permits. Inspect representative maneuvers in expert mode.

In a simulation with Feedforward 80, consistent lag on four of four usable maneuvers, and no priority alert, the example target is 82 (+2), with steps from 81 to 82. The range describes available trials without predicting the outcome.

### Filter ranges

Select an orange value in **Filters and RPM** for the test range, peak count, and simulated extra delay. The first example logs D LPF 2 at 120 Hz, with an exploratory target of 115 Hz and a 115–117 Hz range. The closest cutoff gives the smallest change. All axes share it.

For dynamic low-pass filters, **max** changes only the ceiling. The simulation compares fixed ceilings without modeling throttle variation. Lower ceilings require recurring high-throttle peaks.

### High-throttle TPA

In **Throttle and motors → TPA**, compare similar commands across the throttle breakpoint. Counts show pairs with stronger high-throttle gyro and D oscillations. Inspect both windows in expert mode.

Repeated increases on roll or pitch can generate one shared low-confidence suggestion. In a simulation starting at 50% with breakpoint 1400, the first trial is 51% within 51–52%. The breakpoint and Low TPA stay unchanged. Check mechanics and filtering first.

### TRYP FPV simulator

Open a [TRYP example](data/blackbox/tryp) and choose **Settings → PID and Feedforward**. Select Yaw for the file ending in `131950` or Roll for `132818`. The I row shows the exploratory target and its explanation gives the trial range. Check the priority warnings before testing one change in TRYP. Keep simulator experiments separate from real aircraft.

The reviewed profile is TRYP v3 reporting Betaflight 2026.12.0 (TRYPSIM TrypFC) SIMULATOR with an 8 kHz PID loop, 500 Hz logging and standard resolution. PID Tune reads the packed P, I, D, D Max and feedforward values and translates the simulator's filter names. A displayed filter cutoff can exceed 250 Hz because the control loop runs faster than the recorder.

**Motor speed.** For electrical schema 3 with bidirectional DShot enabled, each raw eRPM unit represents 100 electrical revolutions per minute. Divide by the number of pole pairs to obtain mechanical RPM, then by 60 for motor Hz. With 14 poles, 420 corresponds to 6,000 RPM or 100 Hz. Check the pole count before using motor orders. At 500 Hz logging, a 250 Hz or higher tone cannot be uniquely identified from the gyro alone. PID Tune keeps the telemetry speed and excludes orders above the observable band from peak matching.

**D Max.** In Settings, select Roll or Pitch and inspect D Max. The two examples have D / D Max values of 30 / 40 and 34 / 46 respectively. Yaw has both values at zero. The [Betaflight 2026.12.2 reference](https://github.com/betaflight/betaflight/blob/2026.12.2/src/main/flight/pid_init.c#L481-L492) separates the gyro gain from setpoint advance. TRYP reports 0 and 35. This permits a setpoint contribution under that model. The simulator logs do not establish the instantaneous multiplier or whether the ceiling was reached.

An exploratory reduction requires an enabled path, a ceiling above base D, repeated D peaks, vibration evidence, a clear rebound check and positive motor headroom on at least three complete stops. With only setpoint advance enabled, at least three stop transitions must also show a D peak and a command-aligned feedforward peak. These observations cannot prove boost activation. The two example logs do not justify a D Max trial.

The two recordings use the same settings. They exercise the analysis and cannot validate a change. Orange targets are low-confidence suggestions for the simulator only.

### Betaflight 4.3.1 and 4.5.1

Reimport older logs for **4.3.1 (8d4f005)** and **4.5.1 (77d01ba3b)** profiles. Other 4.x revisions retain raw access. **Flight data** shows decoding, rates in °/s, mode detection, and Acro eligibility.

ANGLE reports per-axis RMS setpoint-to-gyro error. Try the mixed-mode `data/blackbox/btfl_001.bbl`. Only eligible Acro passages inform advice.

### Tracking by mode

Compare Acro or ANGLE error over all eligible frames and after removing the strongest peak. **Frames** shows both counts. Select a row and **Show peak in curves** for setpoint, gyro, and motor margin.

Try both sessions in `data/blackbox/i_09.bbl`. Roll error drops from 25.55 to 7.46 °/s outside the peak in the first and changes little in the second. This view leaves data and advice unchanged.

### Tuning sweeps

Import `ff_0.bbl`, `ff_05.bbl`, and `ff_10.bbl` from `data/blackbox` together. Open **Before / After → Tuning sweeps**. Select a series or check sessions, then choose an axis.

- **RMS error** shows gains, median raw voltage, retained versus eligible windows, relative error, and D effort.
- **Shared classes** counts windows per flight in each setpoint, setpoint change, and throttle class.
- **Settings** lists changed coefficients and sliders. Detection ignores filenames.

Modes stay separate. Check simultaneous changes and confirm the same drone. Median voltage differences over 15% suspend comparison as a provisional precaution.

### Delay and effort

Choose a series and axis in **Tuning sweeps → Delay and effort**. Each column covers one session and mode from 15% throttle. Compare **RMS before alignment** and **Residual RMS** on identical frames. The first error row includes range edges where isolated incidents can dominate.

Across the roll FF series, apparent delay falls from 16 to 4 ms and residual error from 4.17 to 3.33 °/s. Check D effort, 80–300 Hz vibration, possible rebounds, and motor limits before interpreting these descriptive results.

### Delay and effort in the Advisor

In **Diagnostics**, choose stops, feedforward, or filters. On Acro passages from 15% throttle, compare tracking error before and after alignment. Persistent error may remain after accounting for lag. Repeat measurements when commands vary too little.

D and filter details show noise, rebounds, and motor limits where available. In expert mode open the longest eligible Acro segment in Curves. HTML includes the chosen axis. These observations validate no new numerical targets.

### Does a single peak change the advice?

Use **Diagnostics → Show peak in curves** to inspect the passage excluded in the second calculation. The first retains all selected Acro data. The second tests sensitivity to brief tracking errors or D peaks.

Settings and HTML show whether each suggestion persists, depends on another axis, changes, or disappears. Check another flight if it changes or disappears. Stable advice retains its confidence level.

### Suggestions across flights

Assign multiple logs to one profile in **My drones**. Select the reference in **My flights**, then **Settings → Setting history → Suggestions across flights**. This cancelable analysis uses entire sessions' Acro segments outside CHIRP.

The upper table groups active low-confidence suggestions across axes. Select a parameter for per-session ranges and exclusion reasons. **1 / 2** means one of two other comparable files reproduces the suggestion even without the peak. A dash means no other comparable file. Repetition still requires flight verification.

### Are maneuvers comparable?

Choose a suggestion and another flight with identical settings in the lower table. Use **Check maneuvers**, including for flights without the suggestion.

Read active → selected. Rows show pair counts and median rebound, settling, tracking error, and D noise. Select an axis for accepted or rejected stops. **Compare maneuvers** overlays setpoints and throttle. Look for matching direction, amplitude, duration, and throttle even when suggestions agree.

### Repeatability at identical settings

Choose a suggestion, **Variation across files**, and an axis. The upper table compares only stops shared by all eligible sessions. The lower table shows session measurements.

One other file permits median comparison. Two permit an observed range. Eight permit an estimated interval when bounds differ. Without shared stops, try pairwise **Check maneuvers**.

### How much improvement should you look for?

Choose an axis and upper-table metric in **Variation across files**. Median absolute difference measures typical deviations from the active flight with identical settings and shared maneuvers.

With at least eight other files and distinct interval bounds, enter the desired minimum reduction. The threshold is the greater of this minimum and the estimated upper bound for the median difference. With a 1.2 °/s bound and 2 °/s minimum, look for more than 2 °/s. Rebound dropping from 5% to 3% is a two-point reduction. Per-axis and per-metric minima last until the window closes. They guide comparison only.

### Why did this configuration rank higher?

In the objective ranking under **Setting history → Multi-flight trends**, choose a scored configuration and **Score breakdown**. Select a flight when files share settings.

**Δ** shows selected minus active. **Contribution** shows points gained or lost for the objective. Lower D noise can offset worse rebound. Check motor-limit alerts and other changes. The difference threshold compares absolute differences with variation at identical settings when enough repeats exist. A dash means no applicable threshold.

## Advisor checks and packaging

- **Alt+7 → Summary** orders checks and prerequisites. Double-click for evidence. JSON exposes ranges and conflicts in `advisor.plan.synthesis`.
- **Throttle, I and RC** covers TPA, Low TPA, Anti-Gravity, I-Term Relax, Dynamic Idle, and RC smoothing. Select a TPA row to simulate a rate at a throttle position. With `--advisor`, see `advisor.plan.advanced` for checks and theoretical factors.
- **Filters and RPM** lets you select a gyro or D LPF and measured track. Set a delay or attenuation goal for a theoretical Hz range, then **Simulate variant...**. JSON keeps the initial calculation in `advisor.plan.filters`. Custom values stay local.
- In **PID and feedforward**, choose a gain and **See the frames** or **See Control**.

### Package a desktop build

Run `python scripts/qualify_beta.py freeze` in the project environment before testing and building. This writes a versioned snapshot of the source and reference logs to `build/`. Keep the snapshot unchanged through testing. Archive it before starting a new build of the same version.

After the build and smoke test, run `python scripts/package_beta.py linux` or `python scripts/package_beta.py win32`. The manual GitHub Actions option `beta` runs these steps automatically. Packaging checks the snapshot, executable digest, and smoke test receipt. Archives in `dist/` include the binary, license, this guide, candidate snapshot, and manifest. Sample logs remain in the repository.

When migrating from a beta, close the app and back up the entire cache. Try the new build on a copy with `--cache`. For the historical Linux migration rehearsal, `scripts/check_release.py` takes the archived beta and RC2 candidate JSON files as positional arguments.

## Expert mode

After building, open `dist/PIDTune.exe` on Windows x64 or `dist/PIDTune` on Linux x86-64. The offline executable bundles Python, Qt, and the decoder. Git ignores `dist/`.

Drop files or press **Ctrl+O**. Select a session for its summary, frame distribution, segments, settings, and signal catalog. **Export report** saves the latest batch as JSON. Cancellation takes effect between decoding or analysis blocks. Reopening files reuses completed sessions.

### Four walkthroughs

Press **F2**, select **Open both AOS Mini examples…**, and return to the guide for instructions. If prompted, select [data/blackbox/chirp](data/blackbox/chirp). Exercises cover rebound, motor speed, comparison, and checking advice. **Start timer** begins an exercise and **F8** marks evidence. Records are optional and saved locally on request.

### Keyboard navigation

**F1** opens shortcuts. **Alt+1** through **Alt+6** open Dashboard, Curves, PID tracking, Filters and noise, Events, and Diagnostics respectively. **Alt+7** opens Advisor evidence, **Alt+8** compares at least two sessions, and **Alt+9** opens drones. In Events, **F3** moves forward and **Shift+F3** backward.

**Alt+←** retraces tabs in the active flight. Curves restores axis, zoom, and cursors. Switching sessions clears tab history. Each flight remembers its last curve view.

Curve start and event times use seconds from the first frame. Duration uses milliseconds. Hover over the start field for native microseconds. CSV preserves both clocks. Non-increasing time switches navigation to frame indices.

### Dashboard

Keep **Dashboard** open after selecting a flight. P/I/D settings and context appear first. Stops, diagnostics, gyro, tracking, and Advisor checks populate in the background for the entire free Acro session outside CHIRP. **Cancel** stops calculation and **Refresh** restarts it.

Click a measurement or use arrows and **Enter**. Stops opens the first candidate rebound on that axis when available. Choose one gyro band across all axes. Hover for signal and window counts. **Alt+1** returns here. Checks remain exploratory.

### Organize flights by drone

Choose **Drones...**, a session, and **New...**. Verify log details, add known hardware, and optionally attach a local photo. Each drone has a distinct ID even with identical names.

Select a drone and flight, then **Confirm the association**. Name and board suggestions require confirmation. The library snapshots hardware per session. Editing or archiving a profile preserves earlier associations and annotations. Filter by drone, firmware, date, or setting such as `motor_poles=12`.

Enter an even number in **Session poles** and **Save** to correct RPM for this flight. Clear it to restore the log value or confirmed profile fallback. Raw settings remain below the flight list.

### Compare configurations

In **Drones...**, select the reference, **Compare settings...**, and flight B. Changes appear first. Filter by family or search keys including historical Betaflight names. Select a row for sources and raw values. **Reverse A/B** swaps the reference and recalculates relative differences.

**Not comparable** shows missing data, conflicting aliases, or convention differences. Logged settings, confirmed hardware, and RPM map pole counts remain distinct. **Differences in settings...** opens this view for a match from another session.

### Compare two to four flights

Open **Compare...**, check sessions, choose A, and adjust ranges in seconds from each session's start. Choose axis and spectral band, then **Compare**. Ranges persist when reopening the same batch.

Switch references to review differences or open **Settings...**. **Common frequencies** limits transfer to frequencies qualified in all flights. Check coverage and rejection reasons for missing responses.

In maneuver comparison choose a stop from A. Search covers other selected flights on that axis. Stop time must fall within each flight's range. Measurements retain surrounding context. This works even when spectral comparison fails.

### Verify a change on another flight

1. From comparison, **Records…**, or an eligible Advisor evidence card in Diagnostics, choose session A, check, axis, setting, and expected measurement direction. Add an optional note. **Freeze reference A** saves evidence before offering B. Checks use all free Acro regardless of multi-flight ranges. For stop matching, assign both flights to one confirmed profile before freezing A.
2. After an external change, open A and B. Find A in **Records…** and choose **Assess B**. Review changes in **Fixed settings...** and inspect trade-offs. Select evidence and **Open in Curves** for source frames.
3. **Re-evaluate A** adds a revision before choosing B again. **Archive** and **Reopen** retain history in `checks.sqlite`. Results remain readable without open logs. Changes remain descriptive pending tolerance validation.

### Find similar maneuvers

Run detection in **Events** and search from a stop. Search begins in the current session. Select other sessions and confirm drone identity when necessary. A shared confirmed profile is recognized automatically. Different profiles prevent qualification even with matching names. **See refusals** explains incompatibilities. Strict mode halves tolerances.

Select a row for setpoint and throttle differences, clipped peaks, and setting changes. **Open in Curves** marks neutral. The five nearest candidates appear by increasing distance alongside the total eligible count. Ranking details overlay all three setpoints and throttle before the stop and break down distance and excluded criteria.

Choose **Compare A/B...** for post-stop responses. **Overlay** shares axes. **Common Horizon alone** isolates the interval for B − A. **Reverse A/B** swaps maneuvers.

Excluding a pair leaves each maneuver available elsewhere. In **See refusals**, choose **Reintegrate pair** or **Compare manually...** to examine an out-of-tolerance match.

In Diagnostics, analyze the session and select a stop-related passage. The line below shows eligible local matches and the nearest timestamp. **Reference maneuvers…** opens comparison and extends search to other flights from that drone.

### Choose the first Advisor check

**Alt+7** uses the current Curves axis and range. A dashboard Advisor cell opens whole-session measurements for the chosen axis. Only intersections with free Acro count. Yaw objective is optional.

**PID and feedforward** lists logged values and blockers. With `--advisor`, see `advisor.plan.gains.rows` and `advisor.context.<axis>.gains.readings`.

In **Checks**, **First check** clears list filters and selects the first visible item. Recommended checks call for evidence review. Hypotheses need further checks. Preferences are optional. Insufficient data stays separate from measurements showing no discrepancy.

Open **Prerequisites and links** on blocked rows to find hidden checks, inspect D power or mechanical tracks, and compare shared-setting evidence. Hiding affects display only. A filter card can open a static gyro LPF 2 simulation on selected evidence when supported. Local variants cannot clear blockers. Return to the full session for **Before/after...**.

### Verify Advisor evidence

Open **Diagnostics → Evidence Advisor...**, select a check, then **Source curves**. For rebound or low-throttle motor limits, select a stop and same-session match. **Compare A/B...** can overlay responses. A counterexample is a comparable movement without the source criterion.

**Hide** retains observations. Excluding a pair recalculates links both ways. Restore it through **Reference maneuvers… → See refusals** or Events.

```bash
./run.sh --advisor data/blackbox/chirp/20250907_aosmini_00.bbl > advisor.json
```

Read `files[].sessions[].advisor.cards` for axis, logged setting, eligible cases, evidence, and reasons for checking or withholding advice. See `rules` for checks and `evidence` for measurements. Optional `--yaw-objective preserve`, `progressive`, or `responsive` changes preference only. The original eight experimental rules span seven families. The CLI provides no commands to apply to the drone.

### Correct detections

Run detection in **Events**. Select a maneuver to annotate, confirm, exclude, or correct its classification. Filter by **Annotations**. Excluded and misclassified maneuvers remain inspectable outside diagnostic time counts. Restore an earlier revision or initial state and save.

Local `annotations.sqlite` follows file content after renames. After detector changes, review unmatched annotations and recover notes from the new maneuver.

### Inspect diagnostics

Open **Diagnostics → Analyze session**. Check coverage to distinguish unavailable measurements from empty results. Filter findings and open **Measurements** or **Curves** for timestamped evidence. Counts refer to maneuvers, frequency bins, or speed classes by family. Notes and hiding are local. Use **Include masked** to restore hidden findings. Experimental criteria cannot confirm mechanical faults or propwash.

### Browse flight events

1. Open `20250907_aosmini_00.bbl` and **Events → Detect maneuvers**. Detection covers the whole free Acro session regardless of curve range.
2. Select **Stop** to isolate 16 of 64 events. Filter by axis, direction, and throttle context. Shared passage numbers indicate simultaneous events. Use arrow keys or timeline markers.
3. Double-click a row or **Open in Curves**. The cursor marks the event with up to 300 ms before and 500 ms after within the segment. Drag on the timeline for a custom range.

Events are candidates only.

### Measure the response after a maneuver

Select a detected stop and **Measures...**. Blue marks the measurement range. **Measure alone** enlarges the response. Select a limits row to isolate a motor. **Open in Curves** also pins any interrupting new command.

Try **Partial stops** on `20250907_aosmini_00.bbl` and inspect yaw at 319.861193 s. For throttle changes, compare gyro and setpoint power before and after on all axes.

### Inspect noise and locate a peak

1. Select a range or **Whole flight** in Curves. Try `data/blackbox/chirp/20250907_aosmini_00.bbl`.
2. In **Filters and noise**, choose axis and signal and **Analyze this range**. All modes including CHIRP count. Windows never cross gaps or segment boundaries.
3. Compare **Spectrogram**, **Average density**, and **Average FFT amplitude** in Hz. Gray means missing data. Click a pixel for its maximum or use the keyboard to browse windows and bins.
4. Adjust the default 20–90 Hz band and select **Maximum band**. **Open window in Curves** frames native samples, centers a cursor, and adds local power. The **Filtering** preset includes filtered gyro power at 20–90 Hz.

Rerun after changing the range. Pilot inputs can contribute to measured power.

### Read the filter chain

In **Filters and noise**, open the filter chain and select a stage for Blackbox settings and nominal rate. No spectrum calculation is required. Compare gyro and D LPF 2 on `20250907_aosmini_00.bbl`. On `8.bbl`, D LPF 1 varies from 90 to 180 Hz with throttle.

Arrows locate stages including disabled ones. Compatible static PT1, PT2, and PT3 stages show theoretical curves. Adaptive filters retain settings. Unverified revisions show a raw list instead of a diagram.

### Try a filter variant

1. Choose a filter chain row marked **Curve** and **Try a variant...**.
2. Set PT type, cutoff, and observation band. Both curves update together. Compare attenuation for uniform input density and group delay at band center. **Reset** restores the original stage and band.
3. With the exact full-rate input, choose an axis and **Replay the range of Curves**. Otherwise the button explains **Theory alone**. The original nine logs support theoretical comparison only.

Simulation is local and temporary. It cannot change settings or predict flight stability.

### Measure filter chain effects

1. Select a pre- or post-filter gyro in **Filters and noise**. Analyze the range and open gyro comparison. Both signals must share an axis and °/s units. Either can be analyzed alone.
2. Inspect **Common spectra** and **Attenuation and delay**. Try 0–150 Hz on the first AOS Mini. Click a frequency or use the keyboard. Three views share the cursor. Orange dashes and purple areas show logged settings and dynamic ranges.
3. Check coherence and delay calculation bounds. When transfer is hidden, **Power ratio** still compares positive densities. Positive ratios in dB indicate reduction.
4. Choose a shared window and **Open in Curves** for synchronized signals. This measures the chain between the two recorded signals.

### Relate peaks to motor speed

Choose the full first AOS Mini log and roll gyro before filtering. Analyze the range, then open **Throttle, RPM and peaks…**.

Choose **Mixer throttle**, **Mechanical speed**, or **Electrical telemetry** and a motor. For missing pole counts enter a known even value in **Temporary poles**. Zero or switching sessions clears the assumption.

Inspect H1–H3 and candidate peaks. Select a row for classes or click the map for density and window count. Gray means no data. Browse **Source** then **Open in Curves**. The strongest window in the cell comes first, with associated command or telemetry channels. Similar motor speeds may share a peak. Thresholds remain exploratory.

### Measure PID tracking

Frame a range or the entire first AOS Mini flight in Curves. In **PID tracking**, adjust mixer throttle, absolute setpoint amplitude, and direction. **Analyze this range** processes all axes together.

Read durations and errors in °/s. Hover for count and largest error time. Click to open that sample at marker A. **Review the analyzed range** restores the original view.

The header tracks Curves. Results belong to the last calculation until reanalysis, filter changes, or session changes. Only continuous free Acro intervals count. Amplitude and direction filters can yield different durations per axis. These desktop measurements sit outside import JSON.

### Compare pilot maneuvers

1. On `20250907_apex5_00.bbl`, select **Whole flight**, reset PID tracking, analyze, and open maneuvers. Prefer dialog filters because earlier filters may truncate transitions.
2. Choose **Pitch → Onsets**. Inspect setpoint and gyro around threshold crossings. Filter by direction, mean throttle, motor limits, amplitude, or commands on other axes. Stops also show reverse peaks after neutral.
3. **Frequency Influence** shows group weight, weighted count, and transfer change on removal. Hover over weight for all contributions or delay for its band. Original Welch voting remains visible.
4. **Exclude the group** temporarily removes overlapping contexts on this axis. **Undo exclusions** restores them. **Open in Curves** locates recorded frames. Closing clears exclusions.

Candidate thresholds cannot validate tuning or a step response.

### Inspect a CHIRP sweep

Open `20250907_aosmini_00.bbl` and the session CHIRP dialog in **PID tracking**. Analysis covers the entire session independently of Acro range. Select a sweep to open its signals. In **Frequency**, select a bin and **Open the dominant window** for maximum setpoint power.

Choose **Repeatable reference of the axis**. Exclude and restore a repetition to see what remains measurable. Closing clears exclusions. Inspect gain, phase, coherence, apparent delay, and first −3 dB cutoff. For free flight, open the Bode view in **Welch and Wiener...** after analysis. Radio feedforward follows a separate path. The responses remain separate.

### Overlay CHIRP and free flight

Choose **Repeatable reference of the axis → CHIRP and free flight**. The comparison uses the latest tracking analysis for this session or the whole session by default. Vertical lines mark shared frequencies from 5 to 100 Hz. **Frequency Detail** lists exclusions and allowed complex differences.

Try pitch on `20250907_apex5_00.bbl` in free then moderate Acro. Active feedforward on `8.bbl` prevents quantifying the difference.

### Review Advisor measurements

After analysis open **Advisor measurements…**, select an axis and P, I, D, feedforward, or radio. Each card pairs a measurement with a trade-off, such as stop D peak and 100–400 Hz power. Review counts and availability first.

Choose a row and source range, then **Open in Curves**. Median and P95 examples use the closest observed value. Zero is a measurement. A dash means unavailable. Cards are descriptive.

### Overlay axes or two selections

After PID tracking analysis, choose **Overlay…** for roll, pitch, and yaw. To compare ranges, close the overlay, choose **Keep as A**, change the Curves range or tracking filters, rerun, and reopen the overlay for A/B by axis.

**Measured peaks** aligns traces to their own error peaks. The table gives absolute times. Isolate a source or open its native frames. Peaks may represent different maneuvers. **Welch transfer function** and reconstructed steps display only qualified results. **Detail Welch and Wiener...** opens frequencies and source windows. **Release A** or switching sessions clears the reference. Mixer throttle cannot measure motor RPM.

### Contributions and coupling

After analysis, open **Contributions and coupling...**. The axis table separates measured feedforward from configuration. P/I/D/F peaks and RMS use raw controller units.

**Onsets** compares setpoint change, error, and F peak. **Stops** compares D peak and rebound. **Persistent errors** tracks I buildup and recovery. **Coupling** shows secondary inputs and responses during isolated moves. Double-click an observation for native frames and choose **Contributions** to see all terms.

Try full-flight roll on `20250907_aosmini_00.bbl` without filters. Excluding neutral prevents onset and stop detection.

### Inspect drone response

After tracking analysis, open **Welch and Wiener...** and choose an axis. The dialog inherits selection and filters. Start with a whole flight. A 300 ms excerpt is too short.

The summary distinguishes time-domain measurements, at least one qualified Welch frequency, and a reconstructed Wiener step. The dialog explains missing data. Tracking duration reflects filters. Welch coverage counts overlapping samples once.

- Choose a band or bin and **See frequencies**. Rejected bins retain raw coherence when defined but hide gain and phase. The first gap ends continuous coverage from zero. It does not identify the drone cutoff.
- **Welch transfer function** shows gain, phase, and coherence from setpoint to filtered gyro. Gaps mark rejected frequencies. Inspect setpoint power density and rejection reasons by frequency.
- **Reconstructed step response** estimates the unit-command response experimentally with broad, repeatable excitation. Narrow bandwidth prevents reliable rise time or overshoot estimates. Time errors remain available.
- Select a window below and **Open window in Curves** for native frames. **Review the analyzed range** restores the original range.

### Explore curves

Choose a view and axis in **Curves**. **Channels...** searches signals and remembers up to eight custom channels. Missing channels stay marked across flights.

- Check signals and drag rows to reorder. Select a row to change color, hide it, or set bounds. Equal units and scales share a track unless **Separate track** is checked. CSV omits hidden signals and ignores display limits.
- Under **Models**, choose **Save As...**. Starred views are templates. Confirmed channel edits update the active template directly. Use **Duplicate...** before editing a variant. Rename and delete affect local templates. Ranges and cursors belong to the flight.
- Search `motorDelta[0,1]` for motor command difference, `motorMargin` for nearest limit distance, or `acceleration[0]` for the roll gyro derivative. Hover for sources.
- Click a Dashboard or Curves segment, double-click a **Segments** row, or drag on the strip. Width represents frame count. White outlines the selection. **Benchmarks** navigates adjacent segments.
- Inspect cadence and gaps for channel sources, sample rate, and missing ranges. Double-click a gap to zoom around it.
- Copy a reference from **Benchmarks** as JSON with filename, hash, session, axis, channels, bounds, and cursors. Reopen the session, copy the text, and choose **Open the copied reference**. Positions save locally on session change and close.
- Hover for the nearest frame. Zoom with the wheel, drag left to select, or drag right to pan.
- Click twice for A and B. Hover for B − A per channel. **Between A and B** includes both frames. A third click starts over. **Whole flight** resets range and cursors.
- Enter start in seconds and duration in milliseconds, then **Fit to view**. Repeated or reversed timestamps switch navigation to frame indices.
- **Export CSV...** uses native frames, original and relative microseconds, and blanks for missing values. Check file, session, frames, and columns in preview. Concurrent imports preserve the confirmed selection. Errors or cancellation before replacement leave existing files intact.
- Session changes cancel channel or template edits. If preferences cannot be saved, the previous template remains. Pending positions stay in memory for retry on session change and close.

## Builds

### Build on Windows

Install [uv](https://docs.astral.sh/uv/) and run from PowerShell in the repository root.

```powershell
.\build-windows.cmd
.\dist\PIDTune.exe
```

The script uses PyInstaller and verifies startup and decoding of 256 frames. For development, run `uv run --locked --extra desktop pid-tune-gui`.

### Build for Windows from Linux

On Linux x86-64 install [uv](https://docs.astral.sh/uv/), 64-bit Wine (`wine64` or `wine` and `wineserver`), Xvfb, `xvfb-run`, `xauth`, and `flock`. On Debian with uv installed, run the following.

```bash
sudo apt install wine wine64 xvfb xauth util-linux
./build-windows.sh
```

Run the build script as a regular user. The first run needs internet access to prepare a private Wine prefix and Windows x64 CPython under `build/wine/` and install locked Windows dependencies from `uv.lock`. Later builds reuse this environment. No graphical session or `.venv` activation is required.

PyInstaller and the startup test share a virtual display. The script replaces `dist/PIDTune.exe` only after Wine decodes 256 frames from `data/blackbox/chirp/8.bbl` and creates the Arrow cache. Test on native Windows to verify the interface and drivers.

### Build on Linux

```bash
uv run --locked --extra desktop --group bundle python scripts/build_desktop.py
uv run --locked --extra desktop --group bundle python scripts/check_desktop.py
./dist/PIDTune
```

The [GitHub Actions workflow](.github/workflows/desktop.yml) runs Linux and Windows jobs manually or on `v*` and `refonte-*` tags. Binary checks precede artifact creation.

## Command line

Install [uv](https://docs.astral.sh/uv/) and run from the repository root in Bash.

```bash
./run.sh
./run.sh --gui data/blackbox/chirp/8.bbl
./run.sh data/blackbox/chirp/8.bbl > report.json
./run.sh data/blackbox/chirp/*.bbl data/blackbox/good_tune.bbl data/blackbox/stock_tune.bfl > corpus.json
```

Without arguments the script opens Qt. Files alone produce JSON on standard output. See `./run.sh --help`. On first launch uv prepares CPython 3.14 and dependencies pinned in [uv.lock](uv.lock). Relative paths use the calling directory. Original logs remain intact.

For ordinary flights, read `flight_segments` and `free_flight_ranges` in each decoded session. Ranges include the start index and exclude the end. Keep adjacent ranges separate. Inspect `parameters` for settings and `capabilities.axes` for recorded contributions by axis.

Use `./run.sh --progress data/blackbox/chirp/*.bbl > report.json` to send progress to standard error. Ctrl+C preserves a partial report during import. Rerunning reuses completed sessions.

The default cache is `~/.cache/pid-tune-core`. Override it with `--cache DIRECTORY`. For optional comparisons against a trusted `blackbox_decode`, add `--audit` or `--quick`. Normal imports use the built-in decoder.

The installed command is `pid-tune`. From the root, `uv run --locked pid-tune --help` and `uv run --locked python -m pid_tune --help` expose the same interface.

## Project layout

The [package](src/pid_tune/) contains the `cli.py` entry point and import orchestration in `importer.py`.

| Directory | Responsibility |
| --- | --- |
| [desktop](src/pid_tune/desktop/) | Qt window, background imports, and result views |
| [blackbox](src/pid_tune/blackbox/) | Headers, parameters, Orangebox, units, and optional audits |
| [analysis](src/pid_tune/analysis/) | Measurements and block-based time segmentation |
| [storage](src/pid_tune/storage/) | SQLite index, session cache, and Arrow I/O |
| [tests](tests/) | Tests, corpus, and reference hashes |
| [scripts](scripts/) | Builds, binary checks, and benchmarks |

## References

- [Test and audit baselines](data/reference/)
- [CHIRP flight provenance and hashes](data/blackbox/vols_chirp.sha256)
- [Contributing](CONTRIBUTING.md) and [license](LICENSE)

[Orangebox](src/pid_tune/blackbox/orangebox/__init__.py) uses GPL-3.0-or-later.

Stéphane Apiou
