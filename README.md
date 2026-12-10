# Grazetrace

During a lunar graze, a star skims the Moon’s apparent edge (the limb). Lunar ridges can hide and reveal the star several times. Grazetrace helps you place telescopes and predict those contacts at each station.

## Find a graze

Browse the [2027 regional lunar graze calendars](https://jordens.github.io/grazetrace/calendars/). You can also generate a calendar for your own region and interval.

```sh
grazetrace search --year 2027 --bbox=-12,35,45,72 --output europe-2027.html
```

Pan or zoom the map to list the qualifying tracks in view. Select a star to pick the qualifying position nearest the map centre, or click a line to choose a position. The marker shows local graze time in UTC. **Download event for Scout** saves the selected position, time and stellar solution as a Grazetrace event. Street tiles require internet.

The box is west, south, east, north in degrees. Use `--start` and `--end` for a shorter UTC interval (end exclusive). The default catalogue limit is **V ≤ 6.5**. Set `--max-vmag` to change it. In the calendar, filter by UTC month, magnitude, bright or dark limb, angular distance along the limb from the nearer cusp, maximum Sun altitude and minimum star altitude. Clearing the star altitude field includes stars down to the horizon. Clearing the Sun altitude field includes daylight. Stellar magnitudes are catalogue values, including estimates for some entries. During a lunar eclipse, use the lunar phase and eclipse circumstances together to judge visibility. [IOTA maps and selection conventions](https://occultations.org/publications/rasc/2026/nam26grz.htm)

The first search caches the DE440s ephemeris and a fixed edition of the XZ80Q zodiacal star catalogue (about 74 MiB together). Later searches reuse those files and the installed Earth-orientation table. Use `--data` for another cache or `--catalogue` for a local CDS-format `xz80q.dat`. The calculated limits use a spherical lunar limb and zero WGS84 ellipsoidal height for regional scouting. Check flagged double stars and the chosen component before station planning. [Catalogue and field definitions](https://cdsarc.cds.unistra.fr/viz-bin/cat/I/291) · [Regional benchmark](benchmarks/README.md#regional-graze-search)

## First use

**If you received a field sheet**, open the HTML named for your station. It works offline. The timeline shows the array on one UTC scale. Select a contact time to highlight the crossing on the limb, timeline and terrain map. [Profile coordinates](docs/graze_geometry.md#angular-coordinates-on-the-station-profile) · [Timing uncertainties](docs/graze_geometry.md#uncertainty-on-the-stellar-cut)

Preview [station B’s field sheet](https://jordens.github.io/grazetrace/) for the Berlin graze on 30 December 2026, calculated on native 60 m lunar terrain. Open the [Berlin station project](events/berlin.project.json) in the planner to explore and edit all seven sites. The [planning examples](events/README.md) include two more grazes to scout.

**From a checkout** (Python 3.11 or later), use PowerShell on Windows:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\grazetrace --open
```

On Linux or macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/grazetrace --open
```

**From a packaged build**, run the Windows x64 installer and open Grazetrace from Start. On Linux, run `pipx install ./grazetrace-0.1.0-py3-none-any.whl` with the downloaded filename, then `grazetrace --open`. [Manual build artifacts](https://github.com/jordens/grazetrace/actions/workflows/test.yml?query=event%3Aworkflow_dispatch) · [Releases](https://github.com/jordens/grazetrace/releases)

The planner opens in your browser. **Explore stations** calculates the Berlin example with the installed astronomy. **Project JSON** downloads the issued forecast. To resume your own work, choose **Open event or project…**. The console shows the address if you close the tab. Press Ctrl+C in the console to quit.

1. **Scout.** Select a stretch of the graze limit and choose **Calculate station array**. **Global · quick preview** is faster and can miss brief reappearances.
2. **Place instruments.** Select a station on the map or in the position table. Edit its coordinates and aperture height together, then choose **Apply**. You can also drag its pin. To move station A across track, choose **Move station A using plot…**, then click the desired height. Along-track guides help find accessible sites. **Add station on map** adds one alternative. **Replace array on map…** generates a new layout at the clicked location.
3. **Check the site.** Moving a station keeps its aperture height above the WGS84 ellipsoid. Enter a measured height or choose **Use terrain + offset** to set it to the mapped surface plus the project's instrument offset. The mapped surface can include trees or roofs. Check the stellar sightline at the site. [Station heights](docs/data-acquisition.md#station-coordinates-and-heights-in-external-views)
4. **Save and distribute.** On desktop, **Save project** beside the title writes one editable file and remembers the selected station. Choose **Open event or project…** to resume from that file on your next launch. **Download field sheet for station B** in B’s station controls exports that observer’s offline sheet.

New arrays are lettered from the highest stellar ray at closest approach (A) to the lowest. Moving an instrument keeps its name. The tables and timeline follow the current ray-height order.

The desktop file chooser saves work on `event.json` beside it as `event.project.json`. New projects and the example ask where to save. A browser upload opens as a copy. **Save project** shows the destination, and **Saved projects** lets you reopen a recent file after restarting.

## Prepare your own event

Choose **New project** if you know the approximate UTC, a position near the graze limit and the target. Select a loaded target or paste its full Gaia designation, e.g. `Gaia DR4 3599492076508072704`. Bare numeric IDs select DR3.

Choose **Update stellar solution…** while scouting to recalculate the track near the selected stretch, or from the station plan to recalculate contacts at the same apertures. Select the observed component and **Recalculate as a new project**. The original stays open for comparison.

Otherwise open a file:

- **Grazetrace JSON** opens the scout or, if stations are present, the station planner. A saved prediction reopens at its issued station positions.
- **Published text (.txt)** opens the Occult path or RASC annual event browser. Choose a stretch and confirm the stellar solution. Published multiple-star notes help identify which component to use. [Example annual table](https://occultations.org/publications/rasc/2026/nam26grz.htm) · [Single-event Spica path](https://occultations.org/publications/rasc/2024/20241127SpicaSlimit.txt) · [Spica catalogue solution](benchmarks/spica-2024.json)

### Preparing lunar terrain offline

While online, calculate the station array, or warm the cache for a particular event from the command line:

```sh
python -m grazetrace.fetch --event events/berlin.project.json
```

Add `--height-errors` for the polar height-uncertainty grid. Copy the named raster and matching astronomy files when transferring a plan. The terminal workbench prints its data directory at startup. Set `GRAZETRACE_DATA` to share a specific cache with the benchmarks, or use `--data PATH` for one run. [Acquisition and recovery](docs/data-acquisition.md)

For batch prediction and export from an activated environment:

```sh
mkdir -p build
python -m grazetrace.predict station-plan.json build/prediction.json
python -m grazetrace.planner build/prediction.json build/field.html
```

For station measurements in a portable project, run `python -m grazetrace.predict station-plan.json result.project.json --project-only`. Open the result in the planner to continue editing. [Local surveys, maps and offline data](docs/data-acquisition.md)

[Published observations and forecast comparisons](benchmarks/README.md) · [Planner design](docs/design.md) · [Geometry and numerical methods](docs/graze_geometry.md) · [BSD 2-Clause licence](LICENSE) · [Third-party notices](NOTICE.md)

## Development checks

Install the development tools with `python -m pip install --group lint` and `npm ci`. Run `npm run review:complexity` in the activated environment to locate long parameter lists and branching hotspots in the planner.

From the activated Python environment, run `python -m grazetrace.fetch` for the reference kernels and global terrain, then `python -m unittest discover -s tests`. For browser tests run `npm ci`, `npx playwright install --no-shell chromium` and `npm run test:browser`. Set `CHROME_BIN` to use an installed Chromium executable.
