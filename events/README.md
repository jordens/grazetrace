# Planning examples

The planner shows the [Berlin station project](berlin.project.json) as its example when opened without input files. It contains the seven-site plan for SAO 138464 on 30 December 2026. The [Berlin event definition](berlin.json) uses the Gaia DR3 stellar solution and provides a starting point for a fresh plan.

To scout either event below, open its JSON in the planner, select a stretch of the graze limit and calculate the station array.

## 16 Tauri over southern Brandenburg, 21 December 2026

[Open the event definition](zc536-2026.json). XZ 4813 (ZC 536, 16 Tauri) has visual magnitude 5.45. [XZ80Q catalogue](https://cdsarc.cds.unistra.fr/viz-bin/cat/I/291)

The southern mean-limb limit passes 51.6715° N, 13.4350° E at 22:50:22 UTC (23:50:22 CET), about 91 km from Archenhold-Sternwarte. The five suggested sites span 1.28 km roughly 3–4 km north of that limit. The star is at altitude 54°, azimuth 231°. For the initial array, start recording before 22:48 UTC and continue through 22:53 UTC. Moving a site updates its timeline in the planner.

| Station | Latitude °N | Longitude °E | Predicted contacts |
|---|---:|---:|---:|
| A | 51.69822 | 13.43640 | 6 |
| B | 51.70109 | 13.43655 | 6 |
| C | 51.70397 | 13.43670 | 4 |
| D | 51.70684 | 13.43685 | 4 |
| E | 51.70971 | 13.43700 | 6 |

These are scouting positions. Check access and the southwestern sightline before choosing instrument coordinates. The heights used for this forecast came from the local DGM1 bare-earth survey and GCG2016 geoid. [Brandenburg DGM](https://geobasis-bb.de/lgb/de/geodaten/3d-produkte/gelaendemodell/)

The Sun is 62° below the terrestrial horizon. The lunar disc is 93% illuminated, and the smooth limb at the graze position angle lies only about 2″ from the visible sunlit surface. A historical photoelectric occultation of 16 Tauri admitted a double-source fit. The predicted contacts follow one Gaia catalogue direction, so a recorded transition could have more than one step. [Historical occultation analysis](https://doi.org/10.1017/S1539299600000794)

Station B has a predicted 0.16 s reappearance. Halving the timeline sample interval from 0.05 s to 0.025 s preserved all 26 contacts and moved each by at most 2.2 ms. This measures time-sampling sensitivity for the same terrain and astrometry. Actual timing also depends on terrain resolution, stellar structure and instrument position.

## ZC 3380 near Rheinsberg, 12 January 2027

[Open the event definition](zc3380-2027.json). ZC 3380 (SAO 146451) has visual magnitude 5.94. The southern mean-limb limit passes 53.0746° N, 12.8901° E at **18:34 CET (17:34 UTC)**, about 77 km from Archenhold-Sternwarte. During the five-minute prediction window the Moon's centre descends from 22.5° to 22.0°. Check the sightline at azimuth 227°.

At closest approach the Sun is 19.7° below the terrestrial horizon, the lunar disc is 19.8% illuminated and the Sun is 9.0° below the local smooth lunar horizon. At the graze position angle, the apparent limb of the smooth Moon lies **3 arcminutes from the nearest visible sunlit surface**.

The suggested five sites are about 790 m apart and give 4, 6, 4, 4 and 6 contacts from A to E. The first predicted disappearance is at 17:32:03 UTC and the last reappearance at 17:35:53 UTC. Record at least 18:31–18:37 CET. At station B the stellar ray clears the model skyline for 0.17 s but reaches only about 14 m of radial clearance, comparable to the 10 m visible-light Fresnel scale. Look for a flash of uncertain amplitude.
