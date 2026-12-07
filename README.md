# Mooncult

During a lunar graze, a star skims the Moon’s apparent edge (the limb). Lunar ridges can hide and reveal the star several times. Mooncult helps you place telescopes and predict those contacts at each station.

## First use

**If you received a field sheet**, open the HTML named for your station. It works offline. The timeline shows the array on one UTC scale. Select a contact time to highlight the crossing on the limb, timeline and terrain map. [Report axes](docs/graze_geometry.md#reading-the-report-axes) · [Timing uncertainties](docs/graze_geometry.md#uncertainty-on-the-stellar-cut)

[Download station B’s field sheet](docs/2026-12-30_sao-138464_station-b_field-sheet.html) for the 30 December 2026 graze near Berlin. Open it in your browser to see the six selected sites and their predicted contacts. To move the instruments, open the [Berlin station project](events/berlin.project.json) in Mooncult.

**To organise an array on Windows**, run the [Windows x64 installer](https://github.com/jordens/mooncult/releases/latest/download/Mooncult-windows-x64.exe), then open Mooncult from Start. Before the first release, the installer and Linux wheel are available as temporary downloads from successful [manual package builds](https://github.com/jordens/mooncult/actions/workflows/test.yml?query=event%3Aworkflow_dispatch).

**On Linux**, install the [wheel](https://github.com/jordens/mooncult/releases/latest) with `pipx install ./mooncult-0.1.0-py3-none-any.whl` from the download directory, using the downloaded version. Start or reopen the planner from any directory with `mooncult --open`. This requires pipx and Python 3.11 or later.

To run from a source checkout instead, use PowerShell on Windows:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\mooncult --open
```

On Linux or macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/mooncult --open
```

The planner opens in your browser. Try the Berlin example or choose **Open event or project…**. The console shows the address if you close the tab. Press Ctrl+C in the console to quit.

1. **Scout.** Select a stretch of the graze limit and choose **Plan here** to prepare the best available lunar terrain. **Global · quick preview** is faster and can miss brief reappearances.
2. **Place instruments.** Drag a pin, edit its coordinates, or click a cross-track offset. Along-track guides help find accessible sites. **Add station on map** lets you compare an alternative on the same timeline; **Place array on map** replaces the layout.
3. **Check the site.** Enter the measured aperture height above the WGS84 ellipsoid when available. **Look up** estimates surface height, which can include trees or roofs. Check the stellar sightline at the site. [Station heights](docs/data-acquisition.md#station-coordinates-and-heights-in-external-views)
4. **Save and distribute.** On desktop, **Save project** writes one editable file. Choose **Open event or project…** to resume from that file on your next launch. **Download** in a station’s row exports that observer’s field sheet for offline use.

The desktop file chooser saves work on `event.json` beside it as `event.project.json`. New projects and the example ask where to save. A browser upload opens as a copy. **Save project** shows the destination, and **Saved projects** lets you reopen a recent file after restarting.

## Prepare your own event

For a known graze, choose **New project**. Enter the approximate UTC and a position near the limit you intend to scout. Select a loaded target or enter an exact Gaia DR3 source ID. The lookup retrieves epoch, position, space motion and covariance once. The saved project carries the solution. A missing radial velocity is modelled as zero. [Gaia DR3 catalogue fields](https://irsa.ipac.caltech.edu/data/Gaia/dr3/gaia_dr3_source_colDescriptions.html)

Open a published RASC annual graze table to browse the events in that edition. Click a search centre on the map, set the travel radius and visibility cuts, then select an event. A single-event Occult text file opens at its published path. To scout either prediction, choose the target and component from a loaded event, enter its Gaia DR3 source ID, or load its Mooncult JSON. [IOTA prediction sources](https://occultations.org/observing/occultation-predictions/) · [Example annual table](https://occultations.org/publications/rasc/2026/nam26grz.htm) · [Single-event Spica path](https://occultations.org/publications/rasc/2024/20241127SpicaSlimit.txt) · [Spica catalogue solution](benchmarks/spica-2024.json)

To supply an existing project, open its JSON. A project with stations opens in the editor; an event without stations opens in the scout.

### Preparing lunar terrain offline

While online, choose **Plan here**, or warm the cache for a particular event from the command line:

```sh
python -m mooncult.fetch --event events/berlin.project.json
```

Add `--height-errors` for the polar height-uncertainty grid. Copy the named raster and matching astronomy files when transferring a plan. The terminal workbench prints its data directory at startup. Set `MOONCULT_DATA` to share a specific cache with the benchmarks, or use `--data PATH` for one run. [Acquisition and recovery](docs/data-acquisition.md)

For batch prediction and export from an activated environment:

```sh
mkdir -p build
python -m mooncult.predict station-plan.json build/prediction.json
python -m mooncult.planner build/prediction.json build/field.html
```

Run `python -m mooncult.predict --help` for array placement and plot options. To supply local surveys, roads or aerial imagery, see the [example scouting configuration](events/berlin.scouting.json).

[Published observations and forecast comparisons](benchmarks/README.md) · [Planner design](docs/design.md) · [Geometry and numerical methods](docs/graze_geometry.md) · [BSD 2-Clause licence](LICENSE) · [Third-party notices](NOTICE.md)

## Development checks

From the activated Python environment, run `python -m mooncult.fetch` for the reference kernels and global terrain, then `python -m unittest discover -s tests`. For browser tests run `npm ci`, `npx playwright install --no-shell chromium` and `npm run test:browser`. Set `CHROME_BIN` to use an installed Chromium executable.
