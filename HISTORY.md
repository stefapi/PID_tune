# Release notes

## 1.1

PID Tune now guides you from a first Blackbox import to a follow-up flight. You can see which settings deserve attention, why the Advisor suggests a change, and whether the same pattern appears in other flights.

### Guided analysis

- **Overview, Diagnostics, Settings, and Before / After** form the default workflow. Analysis starts automatically when you import a log. Switch to expert mode to inspect the underlying traces without losing your session.
- **My flights** keeps earlier flights open when you import another file. Reimporting the same session refreshes its entry. You can save a reference flight for each drone.
- **Flight data** adds support for Betaflight 4.3.1 and 4.5.1 and separates Acro and ANGLE tracking results. Only eligible Acro segments contribute to tuning suggestions.
- The interface, offline guide, and standalone HTML flight reports are available in 11 languages. You can print the report or save it as a PDF from your browser.

### Tuning Advisor

- Review the recorded value, proposed change, and test range when available for P, I, D, D Max, feedforward, low-pass filters, and high-throttle TPA. Each suggestion explains the evidence, trade-offs, and checks to make before testing.
- Orange values identify **low-confidence suggestions**. These are hypotheses to test. PID Tune never writes settings to the flight controller.
- Separate apparent delay from residual tracking error, compare stops in opposite directions, and examine possible propwash after throttle changes. Check whether removing the largest peak changes a suggestion.
- Prepare a follow-up flight plan with the selected setting, maneuvers to repeat, and measurements to compare.

### Comparing flights

- Match similar stops across flights and overlay the pilot inputs. Compare rebound, settling time, tracking error, D-term noise, and motor margin.
- Review setting history, compare tuning sweeps under similar conditions, and see which suggestions recur across files with identical settings.
- Use personal calibration to measure normal variation, test one change, and repeat the comparison on independent flights. Review confidence intervals and see whether one pair drives the conclusion.
- Rank configurations by flying style and inspect how each measurement contributes to the score.

## 1.0

PID Tune introduced offline Betaflight Blackbox analysis for Linux and Windows, with a Qt desktop application and a command-line interface.

### Import and exploration

- Decode BBL and BFL logs locally with Orangebox. Inspect sessions, available signals, sampling rates, timing gaps, and damaged data. Separate free flight from CHIRP frequency sweeps.
- Organize flights by drone, compare recorded Betaflight configurations, and save annotations locally.
- Explore synchronized traces with custom channel views, zoom, and two measurement cursors. Export selected frames as CSV or import and analysis results as JSON.

### Flight analysis and diagnostics

- Measure setpoint tracking, PID and feedforward contributions, and cross-axis response. Inspect Welch frequency estimates and reconstructed Wiener step responses when the data supports them.
- Analyze spectra, spectrograms, and vibration peaks against throttle and motor speed. Compare gyro signals before and after filtering and simulate static low-pass filter changes.
- Detect stops, reversals, and throttle changes. Inspect potential rebounds and motor limits, find comparable maneuvers, and compare up to four sessions.
- Use the **Tuning Advisor** to prioritize checks for PID gains, filters, RPM, throttle, and radio settings. Inspect the supporting measurements, see which prerequisites are missing, and save a baseline for a follow-up flight.
