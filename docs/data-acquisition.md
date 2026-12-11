# Acquiring and keeping a campaign

Use the station HTML to observe, the project JSON to resume planning, and the scientific cache to reproduce the calculation.

| Artifact | Owner and lifetime |
|---|---|
| Project JSON | Starts with the target, UTC and nearby reference. Scouting adds the stretch and terrain choice. Saving a calculated array adds the adopted station heights, input fingerprints and a dated prediction for every station. |
| Local scouting overrides | A project’s optional `scouting` object can name a preferred road extract, ground or surface survey, or imagery service. For example, `{"scouting":{"ground":"survey-ground.tif"}}` selects a survey in the data directory. A startup file can also take these settings from an adjacent `<stem>.scouting.json`. Field exports automatically select roads covering the stations. |
| Field sheet HTML | Open from disk to view the maps, figures and contact table offline. **Download project** recovers the project as issued. |

### Tracing an issued prediction

Open a saved station project containing `prediction` to view its issued times. **Download issued project** preserves that result. **Recalculate and edit stations** starts a calculation with the editable inputs. **Recalculate with installed astronomy** explicitly adopts a new set of astronomical inputs.

| To check | Where to look in the issued JSON |
|---|---|
| One disappearance or reappearance | Select the same name in `stations` (aperture coordinates and height) and `prediction.stations` (result). Add each endpoint of `dark` in seconds to `prediction.epoch` in UTC. Check `clipped` for a window boundary. `sampling` gives the requested time resolution. |
| Star and observer | `star` records the adopted astrometric values and available catalogue provenance. The Gaia importer sets missing proper-motion components and radial velocity to zero and lists them in `star.provenance.assumed`. A missing or nonpositive parallax gives a direction-only solution. `astronomy_sha256` identifies the JPL kernels and IERS tables. A supplied `pressure_reading` scales the standard atmospheric column. |
| Lunar terrain | `terrain` and `terrain_sha256` identify the actual grid or crop. Check `terrain_error_sha256` when interpreting a reported crest-height error. The provenance can also name the parent DEM. |
| Calculation and uncertainty | `prediction.ray_model` identifies the ray prescription. `prediction.provenance` records the calculation UTC and available software identity, including numerical-library versions in current issues. The station record carries the available stellar, terrain and sampling terms. Each has its own interpretation. [Station model](graze_geometry.md#the-station-prediction) · [Stellar and terrain errors](graze_geometry.md#uncertainty-on-the-stellar-cut) |

An issued project preserves contact results. Reconstructing the ray and skyline at an arbitrary UTC requires the numerical inputs and solver. Current reduction checks the model and input fingerprint; older projects can still display stored times even when they predate that check. Keep an older issue when saving a new comparison. [Reduction and replay](../benchmarks/observations.md#replay-a-fixed-site-comparison)

For historical replay, archive the scientific files named in the project (terrain crop, optional error grid, kernels and IERS data) with the software build. Their digests verify recovered copies if a provider moves or revises a file. The saved aperture coordinates suffice to repeat the contact calculation. Keep the original Earth survey and geoid to repeat a height lookup. The obstruction check fingerprints the sampled surface heights along its three sightlines. The field sheet preserves the map geometry used for scouting and its source credits.

For a published path, the project identifies the original file by SHA-256 and, for an annual table, the selected entry. Keep the original table to check the scouting path.

## File placement and cleanup

The browser, predictor and offline preparation command read the same editable event. A prediction JSON carries that event in `inputs.event`. An explicit raster name selects that file; a saved digest verifies its identity. For an automatic selection, scouting supplies the highlighted stretch and planning duration. A recording replay supplies its instrument positions and actual recording windows. Each produces lunar meridians for the same coverage calculation. The archive's contact labels and quality flags belong to the comparison.

Near the edge of a polar survey, preparation reads a small tangent window first. Its minimum elevation can certify coverage by a smaller fine-terrain crop and avoid a fallback to the coarse global grid. [Depth bound](graze_geometry.md#from-terrain-to-the-edge-of-the-shadow)

Choose one data directory for planning and replay. Command-line tools honour `--data PATH` first. Otherwise the tools and integration tests use `GRAZETRACE_DATA`, then a launch-directory `data/` containing a recognised kernel or global LOLA file, then the per-user Grazetrace cache. The planner prints its choice at startup. Keep authored events, saved plans, field sheets and original surveys in a backed-up campaign directory.

| Files in the working directory | Effect of removal |
|---|---|
| Three reference kernels, global LOLA label and image | The workbench can retrieve the pinned reference versions again while the providers serve them. Keep them for offline planning. Restore both global raster files together when transferring the model. |
| Generated `lola60-cut-*.tif`, campaign-specific lunar crops | Reopening a project rebuilds a missing coordinate-named crop from the local parent or NASA and checks its SHA-256 before caching it. Archive the original for offline replay or recovery across source and GeoTIFF encoder revisions. Supply other named DEMs with the project. |
| `*-ground.tif`, `*-surface.tif`, source surveys and historical comparison inputs | These are organiser-supplied. Preserve originals, provenance and any transformations. The workbench uses the saved instrument height at a fixed pin, but moving that pin or repeating its obstruction check can need the survey again. |
| Generated road GeoJSON and its `.geojson.state`, `*-landmarks.json` | Remove the road file and its coverage sidecar together. Export can reacquire missing layers for the selected area. A later Overture release may differ. The existing offline HTML contains its own vectors. |
| `.grazetrace-part-*` | When a remote raster supplies a usable version validator, completed strips survive an interruption. Repeat the command with the same cache and window. Successful publication removes its strips. Stop processes using the cache before clearing abandoned staging files. |

Keep the inputs needed to reopen your saved plans when cleaning the cache. Restart the planner after replacing input files so the next calculation uses the new data.

## What survives a provider outage

| Input | Acquisition and use today | Recovery or limit |
|---|---|---|
| Candidate event and star | An uploaded path supplies a time and position. Choose a saved stellar solution or look up a Gaia designation in its release. The DR4 importer accepts single-star astrometry from the consolidated catalogue. | The project saves the adopted parameters, covariance and catalogue query for offline use. The annual table covers its published region and year. [Gaia DR4 catalogue](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html) · [RASC coverage](https://occultations.org/publications/rasc/2026/nam26grz.htm) |
| Lunar ephemeris and orientation | The downloader fetches three named JPL files, checks SHA-256, then replaces each local file. A valid local copy skips the request. The orientation and frame kernels are paired with DE440 and the DEM's mean-Earth frame. | Copy the verified files into another installation's data directory. On first installation each currently has one download URL. If it moves, retrieve the same bytes from an archive or another installation and check the digest. A newer kernel requires a deliberate model change. [Pinned inputs](../grazetrace/fetch.py) · [NAIF kernel selection](https://naif.jpl.nasa.gov/naif/kernel_selection.html) |
| Global lunar relief | The same downloader obtains the PDS LOLA cylindrical label and image. At 16 pixels per degree the north–south spacing is about 1.9 km. | Keep the label and image together. This gives a geographically general first look. Fine contact multiplicity depends on relief below that scale. [PDS archive](https://pds-geosciences.wustl.edu/missions/lro/lola.htm) · [Published comparisons](../benchmarks/README.md) |
| Field-resolution lunar relief | The selected stretch or the recording windows determine the lunar meridians. Grazetrace checks containing local crops, then reads missing coverage from the matching local parent or NASA. | A saved project identifies its exact crop. New calculations can reuse any crop containing the native cells they need. [North-polar LOLA and Barker et al. (2025)](https://pgda.gsfc.nasa.gov/products/98) · [South-polar LOLA](https://pgda.gsfc.nasa.gov/products/90) · [Offline preparation](../README.md#preparing-lunar-terrain-offline) |
| Earth rotation and time | Astropy uses packaged IERS data with automatic downloads disabled during prediction. Saved plans fingerprint the two Earth-orientation tables and distinguish forecast and tabulated orientation in the report. | Preserve the matching astropy-iers-data package for replay. For a new campaign beyond coverage, update the package and prepare a new prediction. New predictions record the installed IERS package version as well as the table hashes. [Astropy offline IERS instructions](https://docs.astropy.org/en/stable/utils/iers.html) |
| Station height and local obstructions | The saved project carries the aperture height and its source. | For a new pin, restore the ground survey or use the global height lookup. A local obstruction check also needs the surface survey. [Station heights](#station-coordinates-and-heights-in-external-views) |
| Streets | The interactive map uses OSM tiles. Field export embeds Overture transportation vectors for the final instrument positions, with roughly 1 km of surrounding access routes. The downloader's query bounds determine cache coverage. | The embedded geometry works from disk. Keep the GeoJSON and its release and bounds sidecar for future exports. Overture releases expire, and OSMF prohibits offline tile prefetch. [OSMF policy](https://operations.osmfoundation.org/policies/tiles/) · [Overture retention](https://docs.overturemaps.org/release-calendar/) |
| Aerial photography and navigation | The scout and station maps offer Berlin–Brandenburg orthophotos for events in the service extent. A deployment can supply its own attributed WMS. Imagery loads when selected. The Google Maps station link passes coordinates on click. | The field sheet embeds roads for offline use. For evidence about vegetation or access, record the image date or field observation. [Berlin imagery product](https://geobasis-bb.de/lgb/de/geodaten/luftbilder/luftbilder-aktuell/) · [Maps URL contract](https://developers.google.com/maps/documentation/urls/get-started) |

## Station coordinates and heights in external views

For a local ground survey, supply a WGS84 ellipsoidal-height GeoTIFF (EPSG:4979) ending in `-ground.tif`. Set `DATASET` to its short display name and `SOURCE` to the attribution. Optional `SOURCE_URL`, `EDITION` and `GEOID` tags travel with each sampled height. A saved pin keeps its adopted sample when opened on another machine.

A height lookup uses the local bare-ground survey where available. Elsewhere it estimates WGS84 aperture height by adding the Copernicus GLO-90 surface height, EGM2008 geoid undulation and instrument offset. Roofs and tree canopy can raise the mapped surface above ground. A measured aperture height can be entered directly. For offline lookup, place the Copernicus and NGA rasters under their upstream names in the data directory. [Copernicus tile coverage](https://copernicus-dem-30m.s3.amazonaws.com/readme.html) · [NGA geoid](https://github.com/OSGeo/PROJ-data/blob/master/us_nga/us_nga_README.txt)

The station table displays latitude and longitude to five decimal places. At the equator the last decimal represents about 1.1 m. Use the measured aperture position when assessing a station’s timing uncertainty.

Stellarium Web receives the ellipsoidal height used for the prediction. Where a local ground model covers the pin, PeakFinder receives the instrument offset above that ground in whole metres. KML records the ellipsoidal height and its source in the pin description and places the pin at the derived offset relative to the viewer's terrain if available. A pin labelled **event reference** uses the event author's fallback height. A saved numeric height is reused on reopening. Moving the pin resamples local ground. A scouting configuration can give an ordered list of ground rasters to cover separate parts of an array. [Stellarium observer height](https://github.com/Stellarium/stellarium-web-engine/blob/master/src/observer.h) · [KML altitude modes](https://developers.google.com/kml/documentation/altitudemode)
