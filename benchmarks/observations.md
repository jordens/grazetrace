# Reproducing the graze benchmarks

## Replay a fixed-site comparison

For an expedition with an issued station project and an IOTA 2008 lunar report, select the catalogue identifier as printed in the report. The station link codes must identify the corresponding project apertures. This command uses their saved positions, heights and predicted contact UTCs.

Reduction checks the issued input fingerprint. If a project predates that check, preserve the original and issue a new prediction to a separate file for the comparison.

```sh
grazetrace reduce expedition.project.json observations.dat --iota-target S109952 --output reduction
```

The CSV preserves the reported kind and UTC for every contact. To review a classification, edit the adopted kind in a copy and run `grazetrace reduce expedition.project.json reviewed.csv --output reviewed-reduction`. The SVG shows ray minus skyline at every observation and observed minus calculated time for matched contacts. The optional CSV column `time_accuracy_s` supplies the reported timing tolerance in seconds.

The matcher uses ordered sequence alignment: skip either contact, or pair them and extend the best alignment of the preceding contacts. For each observer, Grazetrace admits only same-kind pairs within `--gate` seconds, maximizes the pair count, then minimizes their total absolute time difference. [Needleman & Wunsch (1970), dynamic programming for sequence alignment](https://www.sciencedirect.com/science/article/pii/0022283670900574)

From the checkout, prepare the terrain and replay both Paint Rock instruments. Set `GRAZETRACE_DATA` to use a specific cache for both commands. [Benchmark results](README.md) · [Test](../tests/test_observed_contacts.py)

```sh
python -m grazetrace.fetch --event benchmarks/paint-rock-2024.json
python tests/test_observed_contacts.py PaintRock
```

For a plot of measured limb heights against the predicted skyline at the recorded UTCs:

```sh
mkdir -p build
python -m grazetrace.predict benchmarks/paint-rock-2024.json build/paint-rock.json
python -m grazetrace.planner build/paint-rock.json build/paint-rock.svg --comparison
```

An observation record may give `time_accuracy_s` as a symmetric tolerance on its recorded UTCs. The residual bars span the sampled ray-minus-skyline values inside each tolerance interval. When a single station covers every plotted limb angle, its ray and clock provide the common axes. Otherwise each skyline is shown relative to its own station ray at reception UTC.

## Japanese arrays

Herald & Gault’s Lunar Occultation Archive contains reported timings and a catalogue reduction using lunar altimetry. The replay starts from the reported UTCs and station coordinates. The extract preserves recording boundaries, blinks and quality flags. The replay scores disappearances and reappearances measured by GPS-timed video frame analysis. Eligible rows have `Meth1=G`, `Time=G`, certainty 1, blank duplicate/error and validity fields, and a positive reported timing accuracy of at most 50 ms. Use each instrument’s WGS84 position and convert its published mean-sea-level height with EGM96. [Archive VI/132C](https://cdsarc.cds.unistra.fr/viz-bin/cat/VI/132C) · [Extract](japan-grazes.csv) · [Catalogue field definitions](https://vizier.cfa.harvard.edu/ftp/cats/VI/132C/ReadMe) · [2014 observations](https://vizier.cfa.harvard.edu/viz-bin/VizieR?-source=VI/132C/lunarocc&CatID=R&CatNum=1072&Graze=G) · [2018 observations](https://vizier.cfa.harvard.edu/viz-bin/VizieR?-source=VI/132C/lunarocc&CatID=R&CatNum=2223&Graze=G)

At each instrument, extend the timed contact span by one second at each end, clipped to known recording limits. Exclude component-labelled edges from single-ray association. Within each uninterrupted sequence, maximize the number of ordered same-kind pairs within one second, breaking ties by total absolute timing residual. A recovered flash requires adjacent eligible R and D rows in the original recording and consecutive corresponding predicted contacts. A separate diagnostic needs no pairing. It measures signed clearance at every quality-qualified UTC, including component-labelled contacts. Positive clearance places the ray outside the model skyline. [Replay implementation](japan.py)

Run each terrain grid for target `1072` (north) or `2223` (south). Supply `--geoid PATH` for a non-default EGM96 GTX. The output prints the raster and geoid hashes.

With global and 60 m terrain respectively, the replay matched 28 and 130 of 136 unlabelled eligible contacts in 2014, and 38 and 109 of 118 in 2018. Use `--compare-interpolation` to compare nearest-cell and bilinear heights on the same depth samples.

```sh
python benchmarks/japan.py 1072
python benchmarks/japan.py 1072 --terrain ldem_16.lbl
```

The catalogue solutions are Gaia DR3 point sources propagated from J2016.0. The archive identifies stellar components for 12 eligible contacts in 2014 and ten in 2018. Comparisons of missed events must account for which component the observer timed. [2014 star](https://vizier.cfa.harvard.edu/viz-bin/asu-tsv?-source=I/355/gaiadr3&Source=3361342187261105152) · [2018 star](https://vizier.cfa.harvard.edu/viz-bin/asu-tsv?-source=I/355/gaiadr3&Source=6265374394490973184) · [Published 2014 terrain comparison, fig. 4](https://www.kwasan.kyoto-u.ac.jp/hosizora/astron/astron26/astron26.pdf#page=35)

## South Leigh

**81 Tauri, 2017.** Use archived video UTCs (reported accuracy 0.040 s) and the observer’s GRAZPREP correspondences. The presentation lists the third measured contact out of order. Three forecast-only bright-limb rows lack sufficient visibility for scoring. For the bright/dark disagreement measure, sum the time the states differ from 19:16:00 UTC through the final timed disappearance at 19:18:19.569. The forecast position was about 7 m from the instrument. [Timings and correspondences](south-leigh-2017.csv) · [IOTA reduction](https://www.stargazer.me.uk/grazes/2017-02-05_GRAZE_81Tau%20SouthLeigh/Reduction-text.JPG) · [Forecast and comparison, slides 10 and 19](https://esop36.de/lections/ESOP36-Graze_Occultation_of_81Tau.pdf#page=19)

Haymes’ photometry is also archived. B/occ sequences 5958 and 5959 cover 19:16:02.040–19:16:42.920 UTC (2,045 samples) and 19:18:03.700–19:18:21.000 UTC (866 samples), both at 20 ms spacing. Four reported contacts fall in the first excerpt and five in the second. The other four lie in the gap. These are excerpts of the benchmark observation itself. The archive’s limb slope and normal motion are calculated metadata. [Herald et al., South Leigh light-curve entries](https://vizier.cds.unistra.fr/viz-bin/VizieR?-source=B/occ/moon&SAO=93978) · [Archive field definitions](https://cdsarc.cds.unistra.fr/viz-bin/ReadMe/B/occ?format=html)

**SAO 109952, 2020.** Use the ten contacts in the forecast screenshot and the eight archived video UTCs (reported accuracy 0.010 s). The forecast and telescope positions are 16 m apart. Replaying the fine grid at the forecast position gives the same eight contacts and changes the mean absolute residual from 0.056 s to 0.031 s. [Timings](south-leigh-2020.csv) · [Forecast screenshot](https://www.stargazer.me.uk/grazes/2020-02-27_GRAZE_S109952_SouthLeigh/780m%20South_GRAZPREP.JPG) · [Archived station and UTCs](https://vizier.cfa.harvard.edu/viz-bin/VizieR?-source=VI/132C/lunarocc&CatNum=109952&Graze=G)

## State and sequence comparison on three arrays

The state score counts seconds of disagreement at a fixed aperture. Score the
interval between adjacent original, eligible, oppositely labelled contacts.
Exclude intervals with a component label on either endpoint. Recording
boundaries, blinks, rejected timings and unknown phenomena interrupt support.
The total is telescope-seconds summed over the recording streams.
Acquisition before the first and after the last contact is outside this score.
All runs use the recorded site and time, with no fitted offsets.

On this support, disagreement is the duration of the symmetric difference of
observed and predicted dark intervals. A single flash of width w shifted by d
contributes 2 min(|d|, w) seconds if both versions lie inside the window.
A missing flash contributes only w. This is why complete-flash counts matter
alongside the two directions of state error.

| Target | Scored time | Global grid disagreement | 60 m grid disagreement |
|---|---:|---:|---:|
| ZC 1072, 2014 north | 969.42 s | 192.10 s | 14.29 s |
| ZC 2223, 2018 south | 1,662.36 s | 122.64 s | 5.92 s |
| SAO 77604, 2023 north | 200.26 s | 17.86 s | 2.00 s |

The timing audit compares reciprocal nearest neighbours with two ordered,
same-kind rules. One maximizes the pair count within a 1 s gate. The other
minimizes the cost of inserting, deleting or moving contacts, adapting the
Victor–Purpura metric to labelled events. A 1 s move costs as much as a deletion
and an insertion together. This scale is a benchmark choice. The two ordered rules
give the same counts for all six replays. For example, 2014 records 474658 and
474659 are successive reappearances explicitly identified as the faint and
bright components. Both interrupt single-ray association.

Changing the edit break-even scale from 0.5 to 2 s raises the 2014
coarse-grid flash count from 0 to 9, compared with 49 to 51 on the fine
grid. These are associations in the same prediction window used by the
historical replay. Report the association rule with any timing result.
[Source rows](japan-grazes.csv) · [Victor & Purpura (1996), temporal edit distance](https://doi.org/10.1152/jn.1996.76.2.1310)

### SAO 77604, Shiga, 11 August 2023

The Occult update contains 50 original archive rows for graze 2023/13.
All three instruments report WGS84 positions, mean-sea-level heights
(99, 92 and 90 m), GPS frame analysis and 0.04 s timing accuracy for the
eligible contacts. The replay converts the heights with EGM96. It uses
Gaia DR3 3443011677589259136 at J2016.0, the sole DR3 source within
5 arcseconds of the XZ80Q position. The RUWE of 1.005 also agrees with
Sôma's independently published identification. His diagram states a height
adjustment and is a reduction. [Gaia source](https://vizier.cfa.harvard.edu/viz-bin/VizieR?-source=I/355/gaiadr3&Source=3443011677589259136)
· [Sôma's reduction](https://mitsurusoma.higoyomi.com/files/sm230811al.png)

Of the 2.00 s of disagreement, 1.995 s is observed dark time predicted
bright. The ten unpaired bright intervals last 0.32–9.41 s. The fine-grid
prediction is bright through essentially all of them, but often merges
bright intervals across short observed disappearances. Removing the
reported timing tolerance from both ends of each scored interval leaves
1.47 s of missed dark time and zero extra dark time in 198.70 s. The model
stays bright throughout three such dark interiors and adds no complete
geometric flash wholly within a dark interior. This
interior score is conditional on the stated timing tolerance; it is not a
confidence interval. Halving the time step from at most 50 to 25 ms preserves
all pair and flash counts and changes total disagreement by about 1 ms.
Mean absolute O−C over the 27 paired contacts is 0.057 s.

Place the [official observations update](https://occultations.org/sw/occult/Latest_Observations.zip)
in the data directory as `Latest_Observations.zip`. The reader verifies the
snapshot hash. The archive data stay with their provider. Run from the checkout:

```sh
.venv/bin/python benchmarks/japan.py 77604 --data data --audit
.venv/bin/python benchmarks/japan.py 77604 --data data --audit --terrain ldem_16.lbl
```

Use `--subdivisions 10` for the finer time-step check.

### XZ 13749, Hannut, 25 October 2024

We applied the same single-ray scorer to an additional two-station campaign
in the pinned archive (2024/8). Both sites reported GPS frame timings with
0.04 s accuracy. The Gaia DR3 source 684705168093860608 matches SAO 80604
in position and proper motion. Run `benchmarks/japan.py 13749 --data data`
with the checkout Python. On 60 m terrain, 34 of 36 contacts paired with a
mean absolute residual of 0.082 s. The two telescopes contributed 30/30 and
4/6 pairs. All 15 scored flashes were recovered, but the model produced 44
contacts and missed 9.196 s of dark time on 221.630 telescope-seconds of known
state. The global grid recovered 1 of 15 flashes and missed 48.944 s of dark
time. Flash recovery alone would hide the surplus contacts and missed darkness.

## Spica

In the Paint Rock replay above, the ten Dunham1 video contacts have a mean absolute timing error of 0.047 s and a mean absolute radial residual of 7.5 m. The eight Dunham2 contacts give 0.141 s and 22.7 m. The radial residual compares the ray and skyline at the recorded UTC. Including the Moon’s translation across ridge depths shifted each contact by less than 0.023 s and preserved the sequence. [Station records](paint-rock-2024.json) · [GRAZPREP KML](https://occultations.org/publications/rasc/2024/RiedelGEfiles4.zip)

Across the 73 sea-level entries in Occult’s southern path, Grazetrace’s closest approach was 0.07–1.26 s later. Solar cusp angles agreed within 0.032° across both published limits. Occult also places component Ab’s path about 100 m south and 0.2 s earlier than Aa’s. Grazetrace models one point source per project. [Event](spica-2024.json) · [Path rows](spica-occult-path.csv) · [Occult southern path](https://occultations.org/publications/rasc/2024/20241127SpicaSlimit.txt) · [Northern path](https://occultations.org/publications/rasc/2024/20241127SpicaNlimit.txt) · [GRAZPREP KML](https://occultations.org/publications/rasc/2024/RiedelGEfiles1.zip)
