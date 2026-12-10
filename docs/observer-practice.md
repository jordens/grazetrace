# Reading published graze predictions

Riedel’s worldwide bright-graze survey for 2026 generally stops at magnitude 5 outside lunar eclipses. For fainter targets, search a year around the observing site in Occult or generate a regional Grazetrace calendar with the desired magnitude limit. The RASC annual table covers North America. [IOTA-ES regional predictions](https://www.iota-es.de/moon/lunar_grazings.html) · [2026 survey limits](https://astro.kretlow.de/cora/joa/358/) · [Occult search instructions](https://occultations.org/publications/rasc/2026/2026iotapredictions.pdf#page=7)

## From a published limit to the field

Occult path rows give UTC and WGS84 positions for a nominal height above mean sea level. Select a row near the intended array and supply the aperture height above the ellipsoid. Grazetrace recalculates the local limit. Applying the publication’s height correction to that result would count the displacement twice. [Example Spica path](https://occultations.org/publications/rasc/2024/20241127SpicaSlimit.txt) · [Import a path](../README.md#prepare-your-own-event)

The IOTA manual illustrates station placement with four horizontal cuts through a printed profile. Its appendix E adjusts a profile along the limit. GRAZPREP overlays a projected profile on Earth at a chosen longitude and mean elevation; Occult can count contact pairs at 100 m offsets. Use the site-specific sequence when comparing a hillside with a published sea-level chart. [IOTA manual, §§5.7.6–5.8 and appendix E](https://www.poyntsource.com/IOTAmanual/IOTA_Observers_Manual_all_pages.pdf#page=94) · [GRAZPREP manual, §§13–15](https://occultations.org/publications/rasc/2025/GRAZPREP5p0Manual.pdf#page=12) · [Occult profile settings](https://occultations.org/publications/rasc/2026/2026iotapredictions.pdf#page=8)

| On the published chart | How to compare it |
|---|---|
| Central graze | Local closest approach can precede or follow the time origin on the campaign sheet. Align the UTCs. |
| PA, AA and CA | Position angle runs east from celestial north. Axis angle runs east from projected lunar north. Cusp angle starts at the named cusp and is conventionally negative on the bright limb. |
| Profile height | Some southern-limit charts draw mountains downward. On Grazetrace’s station profile, positive height puts terrain above the stellar ray on either limb. |
| Number of events | Count individual disappearances and reappearances before comparing totals. In the Paint Rock reduction one “event” is a dark interval with two contacts. |

For measured changes in contact time and count, see the [forecast comparison](../benchmarks/README.md#which-differences-change-a-graze-prediction).

## What the recording can establish

A surveyed site and contact UTC locate a point on the apparent limb. Comparing absolute contact times requires an independently calibrated clock.

For field work, check access, lights and the actual horizon at the installed site. For a report, keep the measured position, height datum, telescope reference point, exposure and UTC calibration with the video. [IOTA recording resources](https://occultations.org/observing/educational-materials/equipment/) · [IOTA site and observation format](https://astro-limovie.info/jclo/reportform/ReportFormat1_0.txt)
