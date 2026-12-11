# Design of the station planner

A published graze candidate identifies a star, a time and a region. The organiser needs to choose accessible instrument positions that sample different parts of the lunar limb. The observer at each instrument needs a recording window and an ordered sequence of disappearances and reappearances.

[Observer workflow and comparison with IOTA, Occult and GRAZPREP](observer-practice.md)

## One editable project

Scout starts from a terrestrial position on or near the intended limit. A published path or the organiser can supply this position. With just a target and approximate UTC, the planner selects the worldwide track sample nearest that time. The project records the adopted stellar solution. For a multiple star, select the component to be observed.

[Project contents and offline field sheets](data-acquisition.md#tracing-an-issued-prediction)

## What each view can resolve

| Decision | Model and output | Where greater precision matters |
|---|---|---|
| Which road to scout | A timed smooth-limb ground track and a terrain band interpolated between regional transects | Recalculate the local transect at the chosen road. Neighbouring regional samples can select different mountains. |
| How far apart to place instruments | Project a reference site's terrain envelope into cross-track offsets. The width of a connected multi-contact band gives room for placement. | Moving a pin along the track or changing its height changes the ray path as well as its cross-track offset. |
| When to record | Solve signed clearance at each instrument and interpolate its zero crossings. Plot direct dark intervals on a common UTC axis. | Extrema near zero can create or remove a pair. Keep the timing grid independent of the display resolution. |
| Which ridge defines a contact | Show the selected site's outer envelope and colour it by attaining depth. Interior crest markers describe other terrain along the ray. | A change of winning ridge can jump in depth while the envelope stays continuous. The display's prominence threshold applies only to interior crests. |

These are different projections of the same event. A kilometre along the ground, a kilometre of projected lunar radius and a kilometre along the stellar ray have different physical meanings. Giving each view its own axes avoids a site-dependent conversion hidden in the artwork. [Projection, contact geometry and numerical bounds](graze_geometry.md)

Choosing a stretch of track sets the campaign origin \(P_0\) on the mean-sphere grazing limit at the scouting height in standard air. Its closest approach defines the lunar map origin and the sky tangent. The nearest UTC minute gives time zero for every station. Saved projects can supply an exact `timeline_epoch`.

The cross-track offset of instrument \(P\) is \((P-P_0)\cdot n_0\) in Earth-fixed metres, with \(n_0\) the outward horizontal normal at the origin. A local displacement \(d\) along the station normal \(n\) changes the displayed offset by \(d(n\cdot n_0)\). Each instrument has its own stellar ray and UTC contact times.

**Station guides.** Let \(n\) be the horizontal unit gradient of smooth-limb clearance at closest approach, \(u\) the ellipsoid normal and \(a=u\times n\). At cross-track offset \(d\), the local line \(p+d n+s a\) preserves the linearised clearance because \(n\cdot a=0\). Project its points back to the instrument-height ellipsoid. Each station guide spans 5 km either side of its pin.

**Local placement limits.** For the active instrument the placement curve uses every station time sample. Divide its signed relief by the interpolated cross-track radial projection to express the curve in ground metres. Moving the horizontal cut through a local maximum or minimum creates or removes a contact pair. A window endpoint admits or loses one crossing. The nearest such levels on either side of zero bound the current sequence in this projected transect. Equal-height turns can exchange pairs even when the total count stays constant. A displaced pin gets a fresh station solution that includes its changed viewing geometry. The projection holds the sampled lunar profile fixed and uses the instrument's ellipsoidal height.

## Temporal sampling

Station predictions evaluate clearance on the full time grid. A brief disappearance and reappearance can fall between consecutive samples. The contact table reports interpolated crossing times. The prediction details compare interval counts on two sampling grids when that check is available.

## Reading a contact across figures

Select a contact time to follow the same crossing on the limb, timeline and terrain map. Each contact has a time, an apparent height and a location on the terrain. The terrain map’s upper time axis follows the zero-depth meridian. A winning crest at another depth can project elsewhere.

Gold on the limb plot marks illuminated samples on the Earth-facing surface and skyline.

## Interfaces to other observing tools

| Observer's task | Tool |
|---|---|
| Recognise the field while setting up | Open Stellarium Web on the stellar azimuth and altitude at the station’s closest-approach UTC, with a 4° field. To hold the view, open Stellarium’s time control and press Pause. Its web link sets the starting instant and the clock runs at real time. [Stellarium Web](https://stellarium-web.org/) |
| Rehearse with the station's terrain horizon in Stellarium Desktop | Open the station in PeakFinder and use its **Export → Horizon for Stellarium**. Load the landscape in Stellarium Desktop. Nearby trees and structures still need a site inspection. [PeakFinder](https://www.peakfinder.com/) · [Stellarium landscapes](https://stellarium.org/en_US/landscapes.html) |
| Compare deployment geometry with oblique imagery | Export the current stations, their along-track guides, the reference transect, mean-limb graze limit with optional UTC labels, and estimated multi-contact band outline. The 200 m ground bearing at each pin identifies which foreground to inspect. Its description gives the stellar elevation. The terrestrial aperture height stays explicitly ellipsoidal in the pin description. [Google Earth altitude modes](https://developers.google.com/kml/documentation/altitudemode) |
| Identify a faint target or close companion on archival images | The station report links to a 15′ DSS2 colour field in CDS Aladin at the supplied ICRS catalogue position. For high proper motion, compare the catalogue reference epoch with the plate epoch before identifying the counterpart. [CDS finding charts](https://aladin.cds.unistra.fr/AladinLite/v2-doc/tutorials/interactive-finding-chart/) |

## Scope of the prediction

The planner predicts geometric contacts for a point source. A stellar companion can gain or lose an entire contact pair and requires its own ray at the relative position for the event epoch. Predicting camera flux also requires source brightness, passband, exposure and a limb model valid at the Fresnel scale. [Illumination and the recorded signal](graze_geometry.md#illumination-and-the-recorded-signal)

A surveyed station and contact UTC locate a point on the apparent limb independently of the DEM. Inferring terrain from several stations requires their shared clock and astrometric errors. [Combining stations on a limb profile](graze_geometry.md#combining-stations-on-a-limb-profile)
