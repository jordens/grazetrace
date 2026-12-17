# Tunstall Forest, 2019-03-26

James Appleton’s video shows two dark intervals of ZC 2401. The Gaia DR3 replay with 60 m terrain and standard air predicts both, plus a short additional disappearance close to the first reappearance. The late pair allows a direct timing comparison with the published Occult forecast. [OASI forecast and recordings, table 2](https://oasi.org.uk/archive/observations/grazing_occs/grazing_occs.php) · [Timing diagram](https://oasi.org.uk/archive/observations/grazing_occs/20190326_ZC2401_timings.png)

| Later contact | Observed UTC | Observed minus Occult | Observed minus Grazetrace |
|---|---|---:|---:|
| Disappearance | 03:30:14 | −6 s | −0.59 s |
| Reappearance | 03:31:48 | +4 s | +0.49 s |

The published video UTCs are rounded to whole seconds. Rounding each endpoint to the nearest second allows up to 1 s of rounding error in their difference. The late interval’s nominal duration residual is +1.08 s for Grazetrace and +10 s for the published Occult forecast. This recording resolves the larger discrepancy, while the smaller one is comparable to the rounding scale.

## What changes the prediction?

The adopted aperture height is 55 m above the ellipsoid, from the reported 10 m above mean sea level and the local EGM96 geoid undulation of 44.884 m. [Field report, p. 18](https://oasi.org.uk/NL/NL_201906.pdf#page=18) · [Event and stellar solution](tunstall-2019.json)

Near the first reappearance the atmosphere moves the ray 22.0 m radially inward. With the same 60 m terrain, the vacuum calculation gives two dark intervals and the standard column gives three. Refining the time step from 50 ms to 1 ms and the skyline tolerance from 0.25 m to 0.001 m changes the extra interval from 27 ms to 43 ms. The refined model predicts 0.448 s clear before the extra dip, with 7.7 m maximum clearance and only 0.50 m penetration. Both are smaller than the 10.3 m Fresnel length at 550 nm. The observer saw no flash on frame review. Predicting its recorded amplitude would require diffraction and integration over the 20 ms exposure.

Changing only the stellar solution to Gaia DR4 in the 50 ms calculation gives the two recorded dark intervals. All four predicted contacts round to the published UTCs. [DR4 source record](https://gea.esac.esa.int/tap-server/tap/sync?REQUEST=doQuery&LANG=ADQL&FORMAT=csv&QUERY=SELECT%20source_id,ref_epoch,ra,dec,parallax,pmra,pmdec,radial_velocity%20FROM%20gaiadr4.gaia_source%20WHERE%20source_id%3D4130337492996407808)

## Reproduce the comparison

The fixed-site test compares the vacuum and standard-air sequences with Appleton’s video over 03:28:55–03:32:00 UTC. [Test](../tests/test_observed_contacts.py)

```sh
python -m grazetrace.fetch --event benchmarks/tunstall-2019.json
python tests/test_observed_contacts.py Tunstall
```
