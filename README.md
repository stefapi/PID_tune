# PID Tune

[![Latest release](https://img.shields.io/github/v/release/stefapi/PID_tune?label=latest%20release&color=2563eb)](https://github.com/stefapi/PID_tune/releases/latest)
[![Total downloads](https://img.shields.io/github/downloads/stefapi/PID_tune/total?color=15803d)](https://github.com/stefapi/PID_tune/releases)
[![Platforms: Linux and Windows x64](https://img.shields.io/badge/platforms-Linux%20%7C%20Windows%20x64-475569)](#quick-start)
[![License: BSD 2-Clause](https://img.shields.io/badge/license-BSD%202--Clause-7c3aed)](LICENSE)

**Analyze Betaflight Blackbox logs, decide what to tune, and check whether your next flight shows an improvement.**

PID Tune is an offline desktop app for Linux and Windows. It compares the rotation rates you command with the rates your gyro records. The **Tuning Advisor** uses tracking errors, vibration levels, and motor output to flag potential problems and explain which settings to check first.

Start with an ordinary Acro flight. You can also analyze **CHIRP** frequency sweeps. All processing happens on your computer, with the drone disconnected.

## Download PID Tune v1.1.0

| Platform | Direct download | How to run |
| --- | --- | --- |
| Windows x64 | [PIDTune.exe](https://github.com/stefapi/PID_tune/releases/download/v1.1.0/PIDTune.exe) | Double-click `PIDTune.exe`. |
| Linux x86-64 | [PIDTune](https://github.com/stefapi/PID_tune/releases/download/v1.1.0/PIDTune) | In the download folder, run `chmod +x PIDTune`, then `./PIDTune`. |

Both the Linux and Windows executables include Python, Qt, and the Orangebox Blackbox decoder. **You do not need to install `blackbox_decode` or any other Betaflight tool to analyze your logs.**

[Release notes](https://github.com/stefapi/PID_tune/releases/tag/v1.1.0) · [SHA-256 checksums](https://github.com/stefapi/PID_tune/releases/download/v1.1.0/SHA256SUMS) · [Quick start](#quick-start) · [First flight](#analyze-your-first-flight) · [Betaflight tools](#betaflight-tools) · [User guide](GUIDE.md)

![AOS Mini flight overview highlighting vibrations linked to motor speed and a list of checks](assets/screenshots/summary.png)

## What can you learn from a flight?

| Question | What PID Tune shows |
| --- | --- |
| Does the drone lag behind stick inputs or bounce back after a stop? | The delay between setpoint and gyro, the error left after time alignment, and individual stops on each axis. |
| Do vibrations follow motor speed? | Spectral peaks, their relationship to motor RPM, and D-term noise. |
| Which setting should I check first? | Prioritized checks, recorded values, and suggested changes or test ranges for PID gains, feedforward, filters, and TPA when the data supports them. |
| Did one incident skew the result? | A second analysis that excludes the largest peak and shows which suggestions change or disappear. |
| Did my last change help? | Tracking error, bounce-back, and control effort across similar maneuvers from different flights. |

## Quick start

Launch the [downloaded executable](#download-pid-tune-v110) and press **Ctrl+O** to open a Blackbox log. Press **F2** for the offline guide.

### Run from source

Install [Git](https://git-scm.com/downloads) and [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands in a terminal.

```sh
git clone https://github.com/stefapi/PID_tune.git
cd PID_tune
uv run --locked --extra desktop pid-tune-gui
```

On first launch, uv needs internet access to download Python 3.14 and the project dependencies. On Linux, you can also start the app with `./run.sh`.

**No log handy?** Open the [AOS Mini flight](data/blackbox/chirp/20250907_aosmini_00.bbl) shown in the screenshots. Run this command from the repository root to load the flight with the interface in English.

```sh
uv run --locked --extra desktop pid-tune-gui --lang en data/blackbox/chirp/20250907_aosmini_00.bbl
```

To build your own executable, see [Building on Windows](GUIDE.md#build-on-windows) or [Building on Linux](GUIDE.md#build-on-linux).

## Supported languages

The interface, offline guide, and HTML flight reports are available in 11 languages.

| Language | Code |
| --- | --- |
| English | `en` |
| French | `fr` |
| German | `de` |
| Spanish | `es` |
| Brazilian Portuguese | `pt-BR` |
| Russian | `ru` |
| Polish | `pl` |
| Italian | `it` |
| Simplified Chinese | `zh-CN` |
| Japanese | `ja` |
| Korean | `ko` |

To change the language, click the language code in the top bar, choose a language, and restart PID Tune.

## Analyze your first flight

1. **Import a log.** Copy a Blackbox file from the drone to your computer. Drag it into the window or press **Ctrl+O**. If the file contains several sessions, pick one in **My flights**.
2. **Read the Overview.** Start with the first check. In this AOS Mini flight, PID Tune flags vibrations linked to motor speed.
3. **Open Diagnostics.** Look at the spectrum and check how often the vibration occurs. In this example, it persists across 27 of the 34 motor speed ranges examined.

   ![Diagnostics showing the vibration spectrum and persistent vibration in 27 of 34 speed ranges](assets/screenshots/diagnostics.png)

4. **Open Settings.** Choose an axis and select a parameter. The panel on the right explains the suggested value, the confidence level, and what to check before testing.

   ![Settings showing the recorded roll P gain and a low-confidence target](assets/screenshots/settings.png)

> [!IMPORTANT]
> Orange values are **low-confidence suggestions**. The numbers in these screenshots apply only to this flight. PID Tune leaves your log and flight controller untouched. Back up your Betaflight profile and change one setting at a time so you can measure its effect.

**No numerical suggestions?** Open **Flight data** to check the firmware revision, available signals, and flight mode. A readable log may contain too few usable Acro maneuvers. ANGLE segments have a separate tracking summary.

## Compare flights

Import another flight in the same window. **My flights** keeps previous sessions available until you close the window. Importing the same session again refreshes its entry.

- In **Before / After**, choose two flights from the same drone. Compare similar maneuvers and check whether lower tracking error came at the cost of more vibration.
- To try a tuning sweep, import [ff_0.bbl](data/blackbox/ff_0.bbl), [ff_05.bbl](data/blackbox/ff_05.bbl), and [ff_10.bbl](data/blackbox/ff_10.bbl) together. Open **Before / After → Tuning sweeps → Delay and effort** and select Roll.
- To see whether a suggestion recurs with the same settings, assign the flights to one profile in **My drones**. Open **Settings → Setting history → Suggestions across flights**.

## Inspect traces and export results

Press **Alt+2** to view traces in expert mode. Zoom with the mouse wheel and click two points to measure the difference between markers A and B. Export the selection as CSV or share an HTML flight report.

![Expert view comparing the setpoint and gyro response during a roll maneuver](assets/screenshots/explorer.png)

For automated analysis, the command-line interface produces JSON. This example includes Tuning Advisor explanations in English.

```sh
uv run --locked pid-tune --lang en --advisor data/blackbox/ff_05.bbl > report.json
```

Run `uv run --locked pid-tune --help` for batch import, cache, and audit options.

## Betaflight tools

| Official tool | Use it to |
| --- | --- |
| [Betaflight App](https://app.betaflight.com/) | Configure Blackbox logging and review PID and filter settings on your flight controller. |
| [Blackbox Explorer](https://blackbox.betaflight.com/) | Replay a log and inspect the recorded signals in your browser. |
| [Betaflight Firmware](https://github.com/betaflight/betaflight) | Find firmware releases and inspect the flight control algorithms. |
| [Blackbox Tools](https://github.com/betaflight/blackbox-tools) | Optionally cross-check decoding with `blackbox_decode`. |

PID Tune is an independent project. The [Orangebox source code](src/pid_tune/blackbox/orangebox/) is included in this repository, so running from source also works without `blackbox_decode`. Only the optional `--audit` and `--quick` comparisons require it.

## Documentation and contributions

- [User guide](GUIDE.md) · [Windows build](GUIDE.md#build-on-windows) · [Linux build](GUIDE.md#build-on-linux)
- [Sample logs](data/blackbox/) · [CHIRP log sources and checksums](data/blackbox/vols_chirp.sha256)
- [Contributing](CONTRIBUTING.md) · [Release notes](HISTORY.md) · [Credits](AUTHORS.md)

See the [BSD 2-Clause license](LICENSE) for the project terms. The [Orangebox decoder](src/pid_tune/blackbox/orangebox/__init__.py) is distributed under GPL-3.0-or-later.
