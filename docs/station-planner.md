# Reading the station planner

| View | What it shows |
|---|---|
| Calendar | A regional smooth-limb ground track. Select a stretch to open Scout. |
| Scout | A multi-contact band interpolated between terrain transects. Calculate the local transect at a candidate road. |
| Station limb | The skyline relative to the selected stellar ray. Gold marks illuminated samples. Depth identifies the ridge that defines the edge. |
| Timeline | Each instrument’s dark intervals on a common UTC axis. Select a contact to locate it on the limb and terrain map. The map’s clock follows the zero-depth meridian, so a crest at another depth can appear offset from its time tick. |

## Placing the array

The campaign origin lies on the mean-sphere grazing limit at the scouting height in standard air. Closest approach there defines the map origin and tangent. Times use the nearest UTC minute unless the project specifies `timeline_epoch`.

Cross-track offset is the Earth-fixed displacement from the origin projected onto its outward horizontal normal. The guides extend 5 km either side of each station along the local grazing limit, at the station’s ellipsoidal height. Along a guide, smooth-limb clearance is constant to first order.

The placement curve converts the selected station’s terrain relief to ground metres at fixed height. Crossing a local extremum can create or remove a pair of contacts. Crossing a window endpoint changes the count by one. Moving an instrument recalculates its ray and skyline at the new aperture. [Ground projection](graze_geometry.md#from-the-shadow-plane-to-the-ground)

## Using a contact in the field

The table gives interpolated crossings of the sampled clearance. A flash shorter than the time step can fall between samples. A geometric flash can also be too shallow to register in a camera exposure. [Contact calculation](graze_geometry.md#the-station-prediction) · [Recorded signal](graze_geometry.md#illumination-and-the-recorded-signal)

| At the station | Tool |
|---|---|
| Identify the field | Stellarium Web opens a 4° field at closest approach. Pause its clock to hold the view. [Stellarium Web](https://stellarium-web.org/) |
| Check the terrain horizon | In PeakFinder, choose **Export → Horizon for Stellarium** to load the station landscape in Stellarium Desktop. [PeakFinder](https://www.peakfinder.com/) · [Stellarium landscapes](https://stellarium.org/en_US/landscapes.html) |
| Find the aperture | Open Google Maps directions or the OpenStreetMap pin for the assigned station. In the offline field sheet, tap another station to inspect its coordinates and prediction window while keeping the assigned station’s contacts in view. |
| Inspect the array in a globe viewer | **Download station array (KML)** includes the issued station windows and the available placement guides. The lunar limb scan follows successive reception times at its labeled aperture height. Station bearings extend 200 m toward the star where pointing was calculated. [KML altitude modes](https://developers.google.com/kml/documentation/altitudemode) |
| Check a faint companion | The Aladin link opens a 15′ DSS2 field at the catalogue position. For a high-proper-motion target, check the plate epoch. [CDS finding charts](https://aladin.cds.unistra.fr/AladinLite/v2-doc/tutorials/interactive-finding-chart/) |

[Comparing published profiles](profile-conventions.md) · [Reopening an issued prediction](data-acquisition.md#tracing-an-issued-prediction)
