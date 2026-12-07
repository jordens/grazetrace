# Design of the station planner

A published graze candidate identifies a star, a time and a region. The organiser needs to choose accessible instrument positions that sample different parts of the lunar limb. The observer at each instrument needs a recording window and an ordered sequence of disappearances and reappearances.

[Observer workflow and comparison with IOTA, Occult and GRAZPREP](observer-practice.md)

## One editable project

An event needs a stellar solution, approximate UTC and a terrestrial seed near the intended limit. Star and time alone leave the geographic branch open. Published paths supply the seed; direct entry supplies it explicitly. An exact catalogue ID makes the selected solution reproducible. A name resolver would need to present catalogue and component alternatives, particularly for bright multiple stars.

The editable project records the inputs needed to recalculate a prediction. Each observer’s field sheet preserves the issued prediction. [File contents, transfer and recovery](data-acquisition.md)

## What each view can resolve

| Decision | Model and output | Where greater precision matters |
|---|---|---|
| Which road to scout | A timed smooth-limb ground track and a terrain band interpolated between regional transects | Recalculate the local transect at the chosen road. Neighbouring regional samples can select different mountains. |
| How far apart to place instruments | Project a reference site's terrain envelope into cross-track offsets. The width of a connected multi-contact band gives room for placement. | Moving a pin along the track or changing its height changes the ray path as well as its cross-track offset. |
| When to record | Solve signed clearance at each instrument and interpolate its zero crossings. Plot direct dark intervals on a common UTC axis. | Extrema near zero can create or remove a pair. Keep the timing grid independent of the display resolution. |
| Which ridge defines a contact | Show the selected site's outer envelope and colour it by attaining depth. Interior crest pixels describe other terrain along the ray. | A change of winning ridge can jump in depth while the envelope stays continuous. The display's prominence threshold applies only to interior crests. |

These are different projections of the same event. A kilometre along the ground, a kilometre of projected lunar radius and a kilometre along the stellar ray have different physical meanings. Giving each view its own axes avoids a site-dependent conversion hidden in the artwork. [Projection, contact geometry and numerical bounds](graze_geometry.md)

The campaign terrestrial coordinate is \(x=(P-P_0)\cdot n_0\) in Earth-fixed metres, with origin at the event’s WGS84 reference and outward normal at its closest approach. On a station’s local transect \(P+d n\), the displayed coordinate is \(x(P)+d(n\cdot n_0)\). Clicking the placement plot inverts this relation to move the selected instrument along its transect. At the same reference closest approach the radial limb direction defines the lunar map origin, and the sky tangent perpendicular to the reference impact vector defines zero along-scan angle. The stellar clearance and contact times still use each instrument’s own ray. Seconds on the page count from the whole UTC second containing the saved timeline epoch (the event epoch for a new plan).

**Station guides.** Let \(n\) be the horizontal unit gradient of smooth-limb clearance at closest approach, \(u\) the ellipsoid normal and \(a=u\times n\). At cross-track offset \(d\), the local line \(p+d n+s a\) preserves the linearised clearance because \(n\cdot a=0\). Project its points back to the instrument-height ellipsoid. Each station guide spans 5 km either side of its pin.

**Local placement limits.** For the active instrument the placement curve uses every station time sample. Divide its signed relief by the interpolated cross-track radial projection to express the curve in ground metres. Moving the horizontal cut through a local maximum or minimum creates or removes a contact pair. A window endpoint admits or loses one crossing. The nearest such levels on either side of zero bound the current sequence in this projected transect. Equal-height turns can exchange pairs even when the total count stays constant. A displaced pin gets a fresh station solution that includes its changed viewing geometry. The projection holds the sampled lunar profile fixed and uses the instrument's ellipsoidal height.

A smooth ground track with local curvature \(\kappa\) separates from its tangent by about \(\kappa s^2/2\). For the prepared Berlin reference, the sampled smooth track departs by less than half a metre at both 5 km endpoints in this local frame. Terrain, height and viewing direction still change the individual contacts. Move the pin to the candidate road for its direct site calculation. The regional band serves searches farther afield.

## Temporal sampling

Station predictions sample the full time grid. Two positive endpoint clearances can enclose an occultation. Skipping a cell of duration Δt would require a bound V on the absolute clearance speed throughout the cell, including changes of winning ridge. If both endpoints have the same sign and each is farther than VΔt/2 from zero, the cell contains no crossing. Interval extrema impose a separate accuracy requirement.

## Reading a contact across figures

At an 800 px time-axis width, a 0.375 s interval occupies one pixel of a five-minute overview. The contact table resolves both endpoints. A contact has a time, an apparent height and a location on the terrain. The terrain map’s upper time axis follows the zero-depth meridian. A winning crest at another depth can project elsewhere.

The limb’s axes are reception time and projected height. A Sun arrow on these axes has no spatial bearing. On the terrain map the projected solar direction has components along scan and starward, but the bearing alone gives neither solar elevation nor ridge shadowing. Gold belongs to the sampled Earth-facing surface and skyline on the limb plot. Each terrain-map cell is a different surface location and would need its own terrain-to-Sun visibility test.

## What terrestrial panoramas contribute

PeakFinder links a viewpoint on the map to a panorama and lets the observer inspect the bearing, elevation angle and distance at a sightline. Its mobile app draws from local terrain. The public panel API distinguishes camera movement from arrival at a viewpoint and updates changed terrain tiles on request. The API describes the results and data lifecycle. Its internal terrain traversal and numerical tolerances are unpublished in that reference. [PeakFinder panel and telescope API](https://fabiz.github.io/PeakFinder-API/) · [Mobile offline workflow](https://www.peakfinder.com/mobile/) · [Terrain sources](https://www.peakfinder.com/about/resources/)

**Geometry.** In an observer's local frame, the terrestrial horizon at a fixed bearing is the maximum of \(\operatorname{atan2}(u,d)\) over terrain on that bearing, with vertical displacement \(u\) and horizontal distance \(d\). For the lunar limb, one station and epoch define a meridian. The maximum is over projected radius \(R(\beta)\cos\beta\). Both calculations can discard a terrain block when its upper bound falls below an attained value. Mooncult uses native polar DEM block maxima and bilinear patches. Height binning can create a spurious contact pair. [Terrain bounds](graze_geometry.md#bilinear-terrain) · [Berlin raster comparison](graze_geometry.md#projected-crests-behind-the-skyline)

**Which ridges to draw.** Scanning from Earth toward the star, a crest rises into view only when its projected height clears the foreground envelope. A farther crest below that envelope can still describe the lunar terrain. Preserve depth-coloured interior crests for that scientific use. Use the first surface hit for visible illumination and the global maximum for contact timings. Each interior point identifies a crest in one time column. Connecting points across columns requires a separate ridge identification.

## A Watts-style locator

Wilds reproduces two distinct products. Twelve annotated P/D maps locate terrain around the mean limb, with positive D toward Earth. The 1,800 libration frames sample apparent height at 0.2° intervals around the limb for different longitude and latitude librations. A sequence of frame readings gives an apparent profile. Mooncult's depth colour has the opposite positive direction and follows the instantaneous stellar ray. Its angular scan axis measures displacement on the sky, a different angle from position around the lunar disc. Historical comparisons also need a datum and angle convention: measured systematic height corrections to Watts reach 0.4″ at some angles. [Wilds’s charts and illustrated grazes](http://iota.jhuapl.edu/watts.htm) · [Digitised catalogue VI/122](https://cdsarc.cds.unistra.fr/viz-bin/ReadMe/VI/122?format=html) · [Morrison & Appleby](https://academic.oup.com/mnras/article/196/4/1013/983335)

The active station’s lunar map locates the contact crests on body-fixed DEM elevation contours. Its axes are orthographic ground kilometres at the origin, oriented along the scan and toward the star at closest approach. Blue and red lines locate the first surface hit from the Earthward and starward ends of the ray during occultation. The black line tracks the skyline throughout the scan. Selecting a contact gives the latitude and longitude of its computed crest. For a historical comparison, align each report in its own viewing geometry before comparing the projected outlines. [Mapped ray geometry](graze_geometry.md#mapping-the-stellar-ray-onto-lunar-terrain)

## Reusable limb data

Occult’s documented LOLA strip extends 20° either side of the mean limb. Its 36,000 circumferential bins by 2,001 depth bins at two bytes per mean height require about 137 MiB. At the mean limb those pitches are approximately 303 m and 606 m. A narrow summit can be averaged into a bin. Wright and Young’s eclipse calculation instead takes the largest projected radius in each angular bin, losing the positions of separate peaks inside it. A station contact depends on the skyline at the stellar meridian. [Occult help, *LOLA limb data*](https://occultations.org/sw/occult/OccultUpdate.zip) · [Wright & Young, §§4–5](https://doi.org/10.3847/1538-3881/ad6b23)

Büttner describes the original Kaguya edition of **LUNLIMB** in enough detail to reconstruct its indexing. For each of 181 longitude librations and 161 latitude librations, it stores 1,200 apparent heights per pole. The libration pitch is 0.1° and the limb samples span 60° of axis angle at 0.05° pitch. That gives 34,969,200 samples per pole. Two bytes per height would occupy about 133 MiB for both poles, an illustrative encoding size. The paper describes 3-D projection in preparing these profiles. [Büttner, Journal for Occultation Astronomy, April–June 2015, pp. 5–7](https://iota-es.de/JOA/JOA2015_2.pdf#page=5)

The version 5 manual identifies a later LOLA-derived dataset prepared for rapid access at all position angles and librations. The reusable installation and regional annual event files have separate lifecycles. A user can vary either libration, inspect height at an axis angle, and calculate contacts at their site. For the Google Earth graphic the manual describes repeating contact calculations at a chosen spacing down to a chosen level below the mean limb. That level is a projected height, distinct from distance along the stellar ray. [GRAZPREP 5 manual, §§1, 4, 14 and 20](https://occultations.org/publications/rasc/2025/GRAZPREP5p0Manual.pdf) · [IOTA-ES distribution](https://iota-es.de/moon/lunar_grazings.html)

GRAZPREP’s current manual describes the controls and output. It leaves the internal interpolation and contact solver unspecified.

**Consequence for short events.** At lunar radius 1737.4 km the historical angular pitch represents 1.52 km along the limb. A peak between adjacent samples can create a whole extra contact pair. A change of viewing angle also changes which peak wins. In a fixed meridional plane a terrain point at projected radius \(x\) and depth \(z\) contributes \(x\cos\theta+z\sin\theta\) after a rotation. At 100 km depth a 0.05° rotation changes its projection by about 87 m to first order. This measures sensitivity to using the wrong view. Interpolating neighbouring maxima has a different error, largest near changes of winner or unresolved terrain. These numbers characterize the historical grid only. Testing a modern exported profile would require a common body frame, radius, viewing geometry and height units before attributing a discrepancy to its algorithm.

**Terrain preparation.** Astronomy kernels serve many events. Choosing a stretch determines the native terrain window, which can serve any subsequent selection it covers. Each instrument position and reception time determines a viewing plane. Solve its skyline and contacts against the cached terrain. A scalar profile table would also need a bound on missed contact pairs between tabulated views and additional terrain for crest depths and illumination. The field observer receives the resulting map and predictions in one HTML file.

## Interfaces to other observing tools

| Observer's task | Tool |
|---|---|
| Recognise the field while setting up | Open Stellarium Web on the stellar azimuth and altitude at the station’s closest-approach UTC, with a 4° field. To hold the view, open Stellarium’s time control and press Pause. Its web link sets the starting instant and the clock runs at real time. [Stellarium Web](https://stellarium-web.org/) |
| Rehearse with the station's terrain horizon in Stellarium Desktop | Open the station in PeakFinder and use its **Export → Horizon for Stellarium**. Load the landscape in Stellarium Desktop. Nearby trees and structures still need a site inspection. [PeakFinder](https://www.peakfinder.com/) · [Stellarium landscapes](https://stellarium.org/en_US/landscapes.html) |
| Compare deployment geometry with oblique imagery | Export the current stations, their along-track guides, the reference transect, mean-limb graze limit with optional UTC labels, and estimated multi-contact band outline. The 200 m ground bearing at each pin identifies which foreground to inspect. Its description gives the stellar elevation. A 3-D clearance ray would require the aperture and Google Earth's terrain in a common vertical datum: even over level ground its rise at horizontal range d is d tan(altitude). Applying that rise relative to terrain at the endpoint adds the intervening change of ground elevation. The terrestrial aperture height stays explicitly ellipsoidal in the pin description. [Google Earth altitude modes](https://developers.google.com/kml/documentation/altitudemode) |
| Identify a faint target or close companion on archival images | The station report links to a 15′ DSS2 colour field in CDS Aladin at the supplied ICRS catalogue position. For high proper motion, compare the catalogue reference epoch with the plate epoch before identifying the counterpart. [CDS finding charts](https://aladin.cds.unistra.fr/AladinLite/v2-doc/tutorials/interactive-finding-chart/) |

## Scope of the prediction

The planner predicts geometric contacts for a point source. A stellar companion can gain or lose an entire contact pair and requires its own ray at the relative position for the event epoch. Predicting camera flux also requires source brightness, passband, exposure and a limb model valid at the Fresnel scale. [Illumination and the recorded signal](graze_geometry.md#illumination-and-the-recorded-signal)

A surveyed station and contact UTC locate a point on the apparent limb independently of the DEM. Inferring terrain from several stations requires their shared clock and astrometric errors. [Combining stations on a limb profile](graze_geometry.md#combining-stations-on-a-limb-profile)

Ray projection and interval extraction extend to other occulting bodies given their ephemeris, time-dependent outline and ground-track uncertainties.
