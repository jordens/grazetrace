# Tunstall Forest, 26 March 2019

James Appleton’s video shows two dark intervals of ZC 2401. Grazetrace’s 60 m standard-atmosphere model predicts both, plus a short additional disappearance close to the first reappearance. The late pair allows a direct timing comparison with the published Occult forecast. [OASI forecast and recordings, table 2](https://oasi.org.uk/archive/observations/grazing_occs/grazing_occs.php) · [Timing diagram](https://oasi.org.uk/archive/observations/grazing_occs/20190326_ZC2401_timings.png)

| Later contact | Observed UTC | Occult minus observed | Grazetrace minus observed |
|---|---|---:|---:|
| Disappearance | 03:30:14 | +6 s | +0.59 s |
| Reappearance | 03:31:48 | −4 s | −0.49 s |

The video UTCs are rounded to whole seconds. Both predictions shorten the late interval. A clock offset would move its two contacts in the same direction.

## What changes the prediction?

At fixed global terrain and instrument height, adopting Gaia DR3 in place of Hipparcos 2 lengthened the late interval by 3.31 s. With Gaia held fixed, changing the ellipsoidal height from 10 m to 55 m lengthened the interval by 1.05 s. The field report gives **10 m above mean sea level**. Adding 44.884 m of EGM96 geoid undulation gives the adopted 55 m. The precise Occult inputs are unknown. [Field report, p. 18](https://oasi.org.uk/NL/NL_201906.pdf#page=18) · [Event and stellar solution](tunstall-2019.json)

Near the first reappearance the atmosphere moves the ray 22.0 m radially inward. With the same 60 m terrain, the vacuum calculation gives two dark intervals and the standard column gives three. Refining the time step from 50 ms to 1 ms and the skyline tolerance from 0.25 m to 0.001 m changes the extra interval from 27 ms to 43 ms. The refined model predicts 0.448 s clear before the extra dip, with 7.7 m maximum clearance and only 0.50 m penetration. Both are smaller than the 10.3 m Fresnel length at 550 nm. The observer saw no flash on frame review. Predicting its recorded amplitude would require diffraction and integration over the 20 ms exposure.

Reducing the model column by 3% removed the dip. Nearby Wattisham reported 1033–1034 hPa sea-level pressure, about 2% **above** the model reference. At fixed profile shape this would strengthen the dip. The regional pressure therefore offers no support for explaining it by a reduced column. [Wattisham METARs, 26 March 2019](https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?station=EGUW&data=metar&year1=2019&month1=3&day1=26&year2=2019&month2=3&day2=27&tz=Etc%2FUTC&format=onlycomma&report_type=3)

With the same 60 m terrain, 55 m aperture height, standard atmosphere and 50 ms sampling, Gaia DR4 yields two dark intervals, from −45.999 to −11.778 s and from +14.296 to +107.698 s relative to 03:30 UTC. The extra 27 ms interval in the corresponding DR3 calculation disappears. All four DR4 contacts lie within 0.31 s of Appleton’s timings, which were reported to whole seconds. [DR4 source record](https://gea.esac.esa.int/tap-server/tap/sync?REQUEST=doQuery&LANG=ADQL&FORMAT=csv&QUERY=SELECT%20source_id,ref_epoch,ra,dec,parallax,pmra,pmdec,radial_velocity%20FROM%20gaiadr4.gaia_source%20WHERE%20source_id%3D4130337492996407808)

## Reproduce the comparison

The fixed-site test compares the vacuum and standard-air sequences with Appleton’s video over 03:28:55–03:32:00 UTC. [Test](../tests/test_observed_contacts.py)

```sh
python -m grazetrace.fetch --event benchmarks/tunstall-2019.json
python tests/test_observed_contacts.py Tunstall
```
