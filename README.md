# Grazetrace

During a lunar graze, a star skims the Moon’s apparent edge (the limb). Lunar ridges can hide and reveal the star several times. Grazetrace helps you place telescopes and predict those contacts at each station.

[How Grazetrace calculates a station contact](docs/graze_geometry.md#the-station-prediction) · [Identify the inputs and software behind an issued forecast](docs/data-acquisition.md#tracing-an-issued-prediction)

## Find a graze

Browse the [2027 regional lunar graze calendars](https://jordens.github.io/grazetrace/calendars/). You can also generate a calendar for your own region and interval.

```sh
grazetrace search --year 2027 --bbox=-12,35,45,72 --output europe-2027.html
```

Pan or zoom to list tracks in view. Click a track to read its local UTC, then choose **Download event for Scout** to plan stations for that stretch.

The regional calendars open at magnitude 7 and include stars through magnitude 8. Reopening a region resumes your search area and observing filters. Bookmark or copy the map address to preserve the displayed magnitude as well. **Reset view** restores the regional overview.

The box is west, south, east, north in degrees. Use `--start` and `--end` for a shorter UTC interval (end exclusive). The default catalogue limit is **V ≤ 6.5**. Set `--max-vmag` to change it. The calendar’s **Coverage and observing cuts** section explains the filters.

The first search caches the DE440s ephemeris and a fixed edition of the XZ80Q zodiacal star catalogue (about 74 MiB together). Later searches reuse those files and the installed Earth-orientation table. Use `--data` for another cache or `--catalogue` for a local CDS-format `xz80q.dat`. The calculated limits use a spherical lunar limb and zero WGS84 ellipsoidal height for regional scouting. Check flagged double stars and the chosen component before station planning. [Catalogue and field definitions](https://cdsarc.cds.unistra.fr/viz-bin/cat/I/291) · [Regional benchmark](benchmarks/README.md#regional-graze-search)

## First use

**If you received a field sheet**, open the HTML named for your station. It works offline. The timeline shows the array on one UTC scale. Select a contact time to highlight the crossing on the limb, timeline and terrain map. [Profile coordinates](docs/graze_geometry.md#angular-coordinates-on-the-station-profile) · [Timing uncertainties](docs/graze_geometry.md#uncertainty-on-the-stellar-cut)

Preview [station B’s field sheet](https://jordens.github.io/grazetrace/) for the Berlin graze on 2026-12-30, calculated on native 60 m lunar terrain. Open the [Berlin station project](events/berlin.project.json) in the planner to explore and edit all seven sites. The [planning examples](events/README.md) include two more grazes to scout.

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
2. **Place instruments.** Select a station on the map or in the position table. Edit its coordinates and aperture height together, then choose **Apply**. You can also drag its pin. Along-track guides help find accessible sites. Choose **Add station** and click its position, or **Scout a new array** to choose another stretch and station count.
3. **Check the site.** Moving a station preserves a manually entered aperture height. For an estimated height the planner looks up the surface at the new position and applies the instrument offset. Enter a measured height or choose **Use terrain + offset** to set it to the mapped surface plus the project's instrument offset. The mapped surface can include trees or roofs. Check the stellar sightline at the site. [Station heights](docs/data-acquisition.md#station-coordinates-and-heights-in-external-views)
4. **Save and distribute.** On desktop, **Save project** beside the title writes one editable file and remembers the selected station. Choose **Open event or project…** to resume from that file on your next launch. **Download field sheet for station B** in B’s station controls exports that observer’s offline sheet.

New arrays are lettered from the highest stellar ray at closest approach (A) to the lowest. Moving an instrument keeps its name. The tables and timeline follow the current ray-height order.

Opening `event.json` on desktop saves your work beside it as `event.project.json`. For new projects and the example, choose a destination. Browser uploads open as copies. Reopen a recent file from **Saved projects**.

## Prepare your own event

Choose **New project** and enter a target and approximate UTC (`YYYY-MM-DD HH:MM`). Use a ZC or XZ number for the lunar catalogue, including bright stars without a Gaia counterpart. For an SAO number, `SAO 138464` requests Gaia DR3 via SIMBAD and `XZ80Q SAO 138464` requests XZ80Q. You can also select a loaded solution or enter a Gaia DR3 or DR4 designation. Bare numeric IDs select DR3. Leave the position blank for a worldwide search within one hour, or enter coordinates for a local stretch.

Under **Prediction details**, choose **Compare stellar solution…** to recalculate the same apertures for another component. The original stays open for comparison.

Otherwise open a file:

- **Grazetrace JSON** opens the scout or, if stations are present, the station planner. An issued project opens its saved station positions and contacts. Choose **Recalculate and edit stations** to start a new calculation with those apertures.
- **Published text (.txt)** opens the Occult path or RASC annual event browser. Choose a stretch and confirm the stellar component. For an Occult path, enter the aperture height above the WGS84 ellipsoid. Grazetrace recalculates the local limit at that height, so applying the published height correction again would count it twice. [Example annual table](https://occultations.org/publications/rasc/2026/nam26grz.htm) · [Single-event Spica path](https://occultations.org/publications/rasc/2024/20241127SpicaSlimit.txt) · [Spica catalogue solution](benchmarks/spica-2024.json)

### Preparing lunar terrain offline

While online, calculate the station array, or warm the cache for a particular event from the command line:

```sh
python -m grazetrace.fetch --event events/berlin.project.json
```

Add `--height-errors` for the polar height-uncertainty grid. [Cache location, transfer and recovery](docs/data-acquisition.md#file-placement-and-cleanup)

For batch prediction and export from an activated environment:

```sh
mkdir -p build
python -m grazetrace.predict station-plan.json build/prediction.json
python -m grazetrace.planner build/prediction.json build/field.html
```

For station measurements in a portable project, run `python -m grazetrace.predict station-plan.json result.project.json --project-only`. Open the result in the planner to continue editing.

[Published observations and forecast comparisons](benchmarks/README.md) · [Reading the station planner](docs/station-planner.md) · [Geometry and numerical methods](docs/graze_geometry.md) · [BSD 2-Clause licence](LICENSE) · [Third-party notices](NOTICE.md)

## Development checks

Install the development tools with `python -m pip install --group lint` and `npm ci`. Run `npm run review:complexity` in the activated environment to locate long parameter lists and branching hotspots in the planner.

From the activated Python environment, run `python -m grazetrace.fetch` for the reference kernels and global terrain, then `python -m unittest discover -s tests`. For browser tests run `npx playwright install --no-shell chromium` and `npm run test:browser`. Set `CHROME_BIN` to use an installed Chromium executable.
