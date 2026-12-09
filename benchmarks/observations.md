# Reproducing the graze benchmarks

## Replay a fixed-site comparison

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

## Japanese arrays

The [Japanese archive extract](japan-grazes.csv) preserves all rows for the two grazes, including recording boundaries, blinks and quality flags. The replay scores disappearances and reappearances measured by GPS-timed video frame analysis. Eligible rows have `Meth1=G`, `Time=G`, certainty 1, blank duplicate/error and validity fields, and a positive reported timing accuracy of at most 50 ms. Use each instrument’s WGS84 position and convert its published mean-sea-level height with EGM96. [Catalogue field definitions](https://vizier.cfa.harvard.edu/ftp/cats/VI/132C/ReadMe) · [2014 observations](https://vizier.cfa.harvard.edu/viz-bin/VizieR?-source=VI/132C/lunarocc&CatID=R&CatNum=1072&Graze=G) · [2018 observations](https://vizier.cfa.harvard.edu/viz-bin/VizieR?-source=VI/132C/lunarocc&CatID=R&CatNum=2223&Graze=G)

At each instrument, extend the timed contact span by one second at each end, clipped to known recording limits. Pair mutually nearest contacts of the same kind within one second, then score eligible pairs. A recovered flash requires adjacent eligible R and D rows in the original recording and consecutive corresponding predicted contacts. Also measure signed clearance at every eligible UTC independently of matching. Positive clearance places the ray outside the model skyline. [Replay implementation](japan.py)

Run each terrain grid for target `1072` (north) or `2223` (south). Supply `--geoid PATH` for a non-default EGM96 GTX. The output prints the raster and geoid hashes.

With global and 60 m terrain respectively, the replay matched 29 and 137 of 148 eligible contacts in 2014, and 41 and 114 of 128 in 2018. Halving the time step preserved both the match and flash counts. Use `--compare-interpolation` to compare nearest-cell and bilinear heights on the same depth samples.

```sh
python benchmarks/japan.py 1072
python benchmarks/japan.py 1072 --terrain ldem_16.lbl
```

The catalogue solutions are Gaia DR3 point sources propagated from J2016.0. The archive identifies stellar components for 12 eligible contacts in 2014 and ten in 2018. Comparisons of missed events must account for which component the observer timed. [2014 star](https://vizier.cfa.harvard.edu/viz-bin/asu-tsv?-source=I/355/gaiadr3&Source=3361342187261105152) · [2018 star](https://vizier.cfa.harvard.edu/viz-bin/asu-tsv?-source=I/355/gaiadr3&Source=6265374394490973184) · [Published 2014 terrain comparison, fig. 4](https://www.kwasan.kyoto-u.ac.jp/hosizora/astron/astron26/astron26.pdf#page=35)

## South Leigh

**81 Tauri, 2017.** Use archived video UTCs (reported accuracy 0.040 s) and the observer’s GRAZPREP correspondences. The presentation lists the third measured contact out of order. Three forecast-only bright-limb rows lack sufficient visibility for scoring. For the bright/dark disagreement measure, sum the time the states differ from 19:16:00 UTC through the final timed disappearance at 19:18:19.569. The forecast position was about 7 m from the instrument. [Timings and correspondences](south-leigh-2017.csv) · [IOTA reduction](https://www.stargazer.me.uk/grazes/2017-02-05_GRAZE_81Tau%20SouthLeigh/Reduction-text.JPG) · [Forecast and comparison, slides 10 and 19](https://esop36.de/lections/ESOP36-Graze_Occultation_of_81Tau.pdf#page=19)

**SAO 109952, 2020.** Use the ten contacts in the forecast screenshot and the eight archived video UTCs (reported accuracy 0.010 s). The forecast and telescope positions are 16 m apart. Replaying the fine grid at the forecast position gives the same eight contacts and changes the mean absolute residual from 0.056 s to 0.031 s. [Timings](south-leigh-2020.csv) · [Forecast screenshot](https://www.stargazer.me.uk/grazes/2020-02-27_GRAZE_S109952_SouthLeigh/780m%20South_GRAZPREP.JPG) · [Archived station and UTCs](https://vizier.cfa.harvard.edu/viz-bin/VizieR?-source=VI/132C/lunarocc&CatNum=109952&Graze=G)

## Spica

In the Paint Rock replay above, the ten Dunham1 video contacts have a mean absolute timing error of 0.047 s and a mean absolute radial residual of 7.5 m. The eight Dunham2 contacts give 0.141 s and 22.7 m. The radial residual compares the ray and skyline at the recorded UTC. Including the Moon’s translation across ridge depths shifted each contact by less than 0.023 s and preserved the sequence. The published GRAZPREP overlays end west of the instruments. [Station records](paint-rock-2024.json) · [GRAZPREP KML](https://occultations.org/publications/rasc/2024/RiedelGEfiles4.zip)

Cloud prevented a recording at the New Mexico Highway 1 site. GRAZPREP predicted seven dark intervals there and Grazetrace predicted five. Across the 73 sea-level entries in Occult’s southern path, Grazetrace’s closest approach was 0.07–1.26 s later. Solar cusp angles agreed within 0.032° across both published limits. Occult also places component Ab’s path about 100 m south and 0.2 s earlier than Aa’s. Grazetrace models one point source per project. [Event](spica-2024.json) · [Path rows](spica-occult-path.csv) · [Occult southern path](https://occultations.org/publications/rasc/2024/20241127SpicaSlimit.txt) · [Northern path](https://occultations.org/publications/rasc/2024/20241127SpicaNlimit.txt) · [GRAZPREP KML](https://occultations.org/publications/rasc/2024/RiedelGEfiles1.zip)

## Other archived records

Rudow–Schönefeld has four published station tracks on common lunar axis-angle and height axes. Sôma applied a +0.040 arcsec height shift (about 75 m at mean lunar distance). The plot supports a comparison of relative contact patterns. An absolute timing benchmark requires the individual aperture coordinates, heights and contact UTCs. The event file supplies an approximate scouting origin. [Published reduction](https://mitsurusoma.higoyomi.com/files/sm260327al.png) · [Event and expedition sources](../events/sao79521-2026.json)

The Saugerties Aldebaran extract preserves three sites. The absolute UTC source for the two video stations is uncertain, and the resolved stellar disk matters for their gradual contacts. [Archive rows](saugerties-2017.csv) · [Field report](https://capitalastronomers.org/SD_year/2017/StarDust_2017_04.pdf#page=4)
