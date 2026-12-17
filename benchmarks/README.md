# How closely do station predictions reproduce recorded grazes?

At Paint Rock in 2024, two telescopes **49 m apart** recorded different sequences as the Moon grazed Spica. Spica reappeared for 0.348 s at one telescope while it remained hidden at the other. At the reported apertures, the replay put the flash at the correct telescope and gave a duration of 0.416 s. Across both sites it recovered all 18 recorded disappearances and reappearances. [Dunham et al., observing sites and light curves](https://occultations.org/publications/rasc/2025/20241127Spica.htm) · [Video reductions](https://occultations.org/publications/rasc/2025/Reducing_A_Graze_With_Pymovie_and_Pyote.pdf#page=3)

## Does fine terrain recover real flashes?

Two Japanese video arrays test how the terrain grid affects geometric contact recovery. We replayed the same stars, stations and observation times against the global elevation grid and the 60 m grid. A recovered flash requires two consecutive predicted contacts matching the recorded reappearance and disappearance, each within one second.

| Recorded flashes recovered | Global grid | 60 m grid |
|---|---:|---:|
| Northern limb, 2014 | 1 of 57 | **51 of 57** |
| Southern limb, 2018 | 6 of 47 | **39 of 47** |

Across all eligible contact UTCs, including unmatched contacts, the median absolute ray-to-skyline distance fell from 66 to 5 m in 2014 and from 74 to 3 m in 2018. Contacts within each graze share the star and lunar terrain. The recovery fractions describe these two events. [Scoring rules, recordings and replay](observations.md#japanese-arrays)

The 2023 SAO 77604 array shows why both state and sequence matter. With 60 m terrain the predicted and observed states disagree for **2.00 s in 200.26 telescope-seconds**, yet only **4 of 14** recorded bright intervals have both bounding contacts reproduced. Several short disappearances that separate bright intervals were missed. [Three-station replay and timing tolerances](observations.md#sao-77604-shiga-11-august-2023)

## How did the published forecasts compare?

These fixed-site replays used 60 m terrain and standard air, with no fitted clock or position correction. The timing comparisons use only contacts identified in both sequences.

| Recording | Contact sequence | Timing against the recording |
|---|---|---|
| South Leigh, 81 Tauri (2017) | Grazetrace recovered all 13 contacts. GRAZPREP 4.03 missed a 5 s flash. | Mean absolute error on the 11 shared contacts: **0.041 s** for Grazetrace, **3.474 s** for GRAZPREP. [Timings and matching](observations.md#south-leigh) |
| South Leigh, SAO 109952 (2020) | Grazetrace recovered all eight contacts. GRAZPREP added a 2 s flash. | Mean absolute error on all eight: **0.056 s** for Grazetrace, **1.949 s** for GRAZPREP. [Forecast and site offset](observations.md#south-leigh) |
| Tunstall, ZC 2401 (2019) | Two dark intervals recorded. The Gaia DR3 replay recovered both and predicted an extra shallow dip. | The later dark interval was about **1 s too short** in Grazetrace and **10 s too short** in Occult. The published UTCs are rounded to whole seconds. [Contact timings and dip](tunstall.md) |

## Which differences change a graze prediction?

At South Leigh in 2017, the published forecast and video disagreed on the star’s visibility for 30.373 s. In Grazetrace, changing only the global grid to the 60 m grid cut disagreement from 11.622 s to 0.490 s. Changing only the stellar catalogue from Gaia to Hipparcos on the fine grid raised it to 2.192 s. The archived forecast’s exact stellar solution is unknown, which limits attribution of the difference between programs. [Scoring window](observations.md#south-leigh)

Tunstall shows the limit of a geometric contact prediction. Standard air introduced a 0.043 s dip in the refined replay. The modelled skyline covered the ray by just 0.50 m, against a 10.3 m Fresnel length. At that scale, diffraction and camera exposure matter for whether a geometric crossing registers on video. [Atmosphere, sampling and exposure](tunstall.md#what-changes-the-prediction)

[Replay a fixed-site comparison](observations.md#replay-a-fixed-site-comparison) · [Spica path and component checks](observations.md#spica)

## Regional graze search

For North America in 2026, the magnitude-6.5 survey recovered all **146** eligible published stellar limits. At **3,487** tabulated positions within 170° W to 50° W and 15° N to 75° N, the median distance to the simplified calendar track was **0.77 km**, the 95th percentile **2.12 km** and the largest **6.47 km**. The median absolute UTC difference at the nearest point was 1.6 s. The comparison matches catalogue identifiers and N/S limit and measures distance to a computed segment near the published UTC. It tests recovery of the published selection, whose observing cuts and eclipse exceptions differ from a magnitude-limited geometric search. [IOTA/RASC reference and path data](https://occultations.org/publications/rasc/2026/nam26grz.htm)

```sh
grazetrace search --year 2026 --bbox=-170,15,-50,75 --output north-america.html
python benchmarks/survey.py north-america.html
```

CI runs this comparison on pushes and pull requests. The benchmark caches a checksum-pinned copy of the published table and requires all 3,487 positions across the 146 limits to fall within 20 km of a matching track.
