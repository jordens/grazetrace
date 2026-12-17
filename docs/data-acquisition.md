# Acquiring and keeping a campaign

Use the station HTML to observe, the project JSON to resume planning, and the scientific cache to reproduce the calculation.

| Artifact | Owner and lifetime |
|---|---|
| Project JSON | Starts with the target, UTC and nearby reference. Scouting adds the stretch and terrain choice. Saving a calculated array adds the adopted station heights, input fingerprints and a dated prediction for every station. |
| Local scouting overrides | A project’s optional `scouting` object can name a preferred road extract, ground or surface survey, or imagery service. For example, `{"scouting":{"ground":"survey-ground.tif"}}` selects a survey in the data directory. A startup file can also take these settings from an adjacent `<stem>.scouting.json`. Field exports automatically select roads covering the stations. |
| Field sheet HTML | Open from disk to view the maps, figures and contact table offline. **Download project** recovers the project as issued. |

## Tracing an issued prediction

Open a saved station project containing `prediction` to view its issued times. **Download issued project** preserves that result. **Recalculate and edit stations** starts a calculation with the editable inputs. **Recalculate with installed astronomy** explicitly adopts a new set of astronomical inputs.

| To check | Where to look in the issued JSON |
|---|---|
| One disappearance or reappearance | Select the same name in `stations` (aperture coordinates and height) and `prediction.stations` (result). Add each endpoint of `dark` in seconds to `prediction.epoch` in UTC. Check `clipped` for a window boundary. `sampling` gives the requested time resolution. |
| Star and observer | `star` records the adopted astrometric values and available catalogue provenance. The Gaia importer sets missing proper-motion components and radial velocity to zero and lists them in `star.provenance.assumed`. A missing or nonpositive parallax gives a direction-only solution. `astronomy_sha256` identifies the JPL kernels and IERS tables. A supplied `pressure_reading` scales the standard atmospheric column. |
| Epochs and lunar frame | Read the Gaia parameters at the catalogue reference epoch (TCB Julian year). Current issues record the UTC to which the star was propagated in `prediction.provenance.stellar_propagation_epoch_utc`, and the terrain's body-fixed frame in `prediction.provenance.lunar_frame`. Use `prediction.epoch` as the origin of the contact times. |
| Lunar terrain | `terrain` and `terrain_sha256` identify the actual grid or crop. Check `terrain_error_sha256` when interpreting a reported crest-height error. The provenance can also name the parent DEM. |
| Calculation and uncertainty | `prediction.ray_model` identifies the ray prescription. `prediction.provenance` records the calculation UTC and available software identity, including numerical-library versions in current issues. The station record carries the available stellar, terrain and sampling terms. Each has its own interpretation. [Station model](graze_geometry.md#the-station-prediction) · [Stellar and terrain errors](graze_geometry.md#uncertainty-on-the-stellar-cut) |

An issued project stores the contacts. Replay at another UTC requires the solver and matching scientific inputs. Current reductions verify the input fingerprint. [Reduction and replay](../benchmarks/observations.md#replay-a-fixed-site-comparison)

For replay, archive the software build and the terrain, error grid (if used), kernels and IERS tables listed in the project. Verify recovered files against their digests. The saved aperture suffices for contact timing. Repeating a height lookup also requires the survey and geoid. The obstruction check fingerprints the sampled heights along its three sightlines.

For a published path, the project identifies the original file by SHA-256 and, for an annual table, the selected entry. Keep the original table to check the scouting path.

## File placement and cleanup

The browser and CLI share the editable event (`inputs.event` in prediction JSON). A named raster selects a specific file. Automatic selection uses the scouting stretch and duration, or the instruments and recording windows for a replay.

At a polar survey boundary, the minimum elevation in a small tangent window can certify fine-grid coverage. [Depth bound](graze_geometry.md#from-terrain-to-the-edge-of-the-shadow)

Choose one data directory for planning and replay. Command-line tools honour `--data PATH` first. Otherwise the tools and integration tests use `GRAZETRACE_DATA`, then a launch-directory `data/` containing a recognised kernel or global LOLA file, then the per-user Grazetrace cache. The planner prints its choice at startup. Keep authored events, saved plans, field sheets and original surveys in a backed-up campaign directory.

| Files in the working directory | Effect of removal |
|---|---|
| Three reference kernels, global LOLA label and image | The workbench can retrieve the pinned reference versions again while the providers serve them. Keep them for offline planning. Restore both global raster files together when transferring the model. |
| Generated `lola60-cut-*.tif`, campaign-specific lunar crops | Reopening a project rebuilds a missing coordinate-named crop from the local parent or NASA and checks its SHA-256 before caching it. Archive the original for offline replay or recovery across source and GeoTIFF encoder revisions. Supply other named DEMs with the project. |
| `*-ground.tif`, `*-surface.tif`, source surveys and historical comparison inputs | These are organiser-supplied. Preserve originals, provenance and any transformations. The workbench uses the saved instrument height at a fixed pin, but moving that pin or repeating its obstruction check can need the survey again. |
| Generated road GeoJSON and its `.geojson.state`, `*-landmarks.json` | Remove the road file and its coverage sidecar together. Export can reacquire missing layers for the selected area. A later Overture release may differ. The existing offline HTML contains its own vectors. |
| `.grazetrace-part-*` | When a remote raster supplies a usable version validator, completed strips survive an interruption. Repeat the command with the same cache and window. Successful publication removes its strips. Stop processes using the cache before clearing abandoned staging files. |

Restart the planner after replacing cached inputs.

## What survives a provider outage

| Input | Acquisition and use today | Recovery or limit |
|---|---|---|
| Candidate event and star | An uploaded path supplies a time and position. Choose a saved stellar solution or look up a Gaia designation in its release. The DR4 importer accepts single-star astrometry from the consolidated catalogue. | The project saves the adopted parameters, covariance and catalogue query for offline use. The annual table covers its published region and year. [Gaia DR4 catalogue](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html) · [RASC coverage](https://occultations.org/publications/rasc/2026/nam26grz.htm) |
| Lunar ephemeris and orientation | The downloader checks the SHA-256 digest of each of the three JPL kernels. The orientation and frame kernels realize the DEM’s mean-Earth frame. | A verified copy works offline. If a URL moves, recover the same bytes from an archive or another installation. [Pinned inputs](../grazetrace/fetch.py) · [NAIF kernel selection](https://naif.jpl.nasa.gov/naif/kernel_selection.html) |
| Global lunar relief | The same downloader obtains the PDS LOLA cylindrical label and image. At 16 pixels per degree the north–south spacing is about 1.9 km. | Keep the label and image together. This gives a geographically general first look. Fine contact multiplicity depends on relief below that scale. [PDS archive](https://pds-geosciences.wustl.edu/missions/lro/lola.htm) · [Published comparisons](../benchmarks/README.md) |
| Field-resolution lunar relief | The selected stretch or the recording windows determine the lunar meridians. Grazetrace checks containing local crops, then reads missing coverage from the matching local parent or NASA. | A saved project identifies its exact crop. New calculations can reuse any crop containing the native cells they need. [North-polar LOLA and Barker et al. (2025)](https://pgda.gsfc.nasa.gov/products/98) · [South-polar LOLA](https://pgda.gsfc.nasa.gov/products/90) · [Offline preparation](../README.md#preparing-lunar-terrain-offline) |
| Earth rotation and time | Prediction uses the installed IERS tables offline. The project records both digests and the package version. | Preserve the matching `astropy-iers-data` package for replay. To extend forecast coverage, update it and issue a new prediction. [Astropy IERS instructions](https://docs.astropy.org/en/stable/utils/iers.html) |
| Station height and local obstructions | The saved project carries the aperture height and its source. | For a new pin, restore the ground survey or use the global height lookup. A local obstruction check also needs the surface survey. [Station heights](#station-coordinates-and-heights-in-external-views) |
| Streets | The interactive map uses OSM tiles. Field export embeds Overture transportation vectors for the final instrument positions, with roughly 1 km of surrounding access routes. The downloader's query bounds determine cache coverage. | The embedded geometry works from disk. Keep the GeoJSON and its release and bounds sidecar for future exports. Overture releases expire, and OSMF prohibits offline tile prefetch. [OSMF policy](https://operations.osmfoundation.org/policies/tiles/) · [Overture retention](https://docs.overturemaps.org/release-calendar/) |
| Aerial photography and navigation | The scout and station maps offer Berlin–Brandenburg orthophotos for events in the service extent. A deployment can supply its own attributed WMS. Imagery loads when selected. The Google Maps station link passes coordinates on click. | The field sheet embeds roads for offline use. For evidence about vegetation or access, record the image date or field observation. [Berlin imagery product](https://geobasis-bb.de/lgb/de/geodaten/luftbilder/luftbilder-aktuell/) · [Maps URL contract](https://developers.google.com/maps/documentation/urls/get-started) |

## Station coordinates and heights in external views

For a local ground survey, supply a WGS84 ellipsoidal-height GeoTIFF (EPSG:4979) ending in `-ground.tif`. Set `DATASET` to its short display name and `SOURCE` to the attribution. Optional `SOURCE_URL`, `EDITION` and `GEOID` tags travel with each sampled height. A saved pin keeps its adopted sample when opened on another machine.

A new station uses the local bare-ground survey where available. Within Germany’s bounding box the next lookup sends the pin coordinates to Höhendaten Deutschland. A successful DGM1 response supplies DHHN2016 ground height, state attribution, survey date and tile identity. The first successful lookup caches the verified BKG quasigeoid grid (about 1 MB). Adding its height anomaly converts the survey height to ellipsoidal ground height before applying the instrument offset. The project saves the adopted sample for replay. [DGM1 point service](https://hoehendaten.de/api-pointrequest.html) · [BKG quasigeoid](https://cdn.proj.org/de_bkg_README.txt)

For global coverage, Grazetrace uses a local Copernicus GLO-90 tile when present. Otherwise it queries Open-Meteo's 2021 GLO-90 point service and falls back to sampling the native raster if the point service is unavailable. These two sampling paths can give different heights, particularly on slopes. The project saves the actual sample and its provenance. Both paths add the EGM2008 geoid undulation and the instrument offset. Buildings and canopy can raise this surface above bare ground. The free Open-Meteo endpoint is for non-commercial use. Set `GRAZETRACE_ELEVATION=direct` for German DGM1 and direct Copernicus raster access without Open-Meteo. The default is `point`. [Point service](https://open-meteo.com/en/docs/elevation-api) · [Terms](https://open-meteo.com/en/terms) · [Native tiles](https://copernicus-dem-30m.s3.amazonaws.com/readme.html)

**Planning without a terrain connection.** Set `GRAZETRACE_ELEVATION=offline` to restrict terrestrial height lookups to saved and local data. Other downloads, including lunar inputs, basemaps and offline vector exports, have their own acquisition rules.

| Observer task | Data needed offline |
|---|---|
| Read an exported sheet, or reuse a fixed project's aperture | The sheet embeds the result; the project carries the numeric aperture. Recalculating contacts also requires the project's astronomical and lunar inputs. |
| Reapply an instrument offset at a saved pin | The saved terrain sample. A measured aperture alone gives no underlying ground height. |
| Place or move an estimated station, including a proposed array | A covering ellipsoidal ground survey, or the appropriate native GLO-90 tile **and** `us_nga_egm08_25.tif` in the data directory. A successful online point lookup saves a pin, not adjacent terrain. Range reads of remote rasters create no persistent offline tiles. A measured aperture can be entered directly. |
| Check nearby obstacles | A covering local `*-surface.tif` along the sightline. A bare-ground point cannot describe trees or buildings. |

Prepare a survey of the intended relocation area when field edits matter. The German quasigeoid alone supplies a height conversion, not the underlying terrain. A global raster tile alone lacks its conversion to ellipsoidal height. Without coverage, automatic placement can use an explicitly labelled nonzero event reference height; an explicit terrain lookup requires an actual sample. [Geoid grid](https://github.com/OSGeo/PROJ-data/blob/master/us_nga/us_nga_README.txt)

The position table rounds coordinates to five decimal places (about 1.1 m in latitude). The saved project carries the adopted coordinates.

Stellarium Web receives the ellipsoidal height used for the prediction. Where a local ground model covers the pin, PeakFinder receives the instrument offset above that ground in whole metres. KML records the ellipsoidal height and its source in the pin description and places the pin at the derived offset relative to the viewer's terrain if available. A pin labelled **event reference** uses the event author's fallback height. A saved numeric height is reused on reopening. Moving the pin resamples local ground. A scouting configuration can give an ordered list of ground rasters to cover separate parts of an array. [Stellarium observer height](https://github.com/Stellarium/stellarium-web-engine/blob/master/src/observer.h) · [KML altitude modes](https://developers.google.com/kml/documentation/altitudemode)
