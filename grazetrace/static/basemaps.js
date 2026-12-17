/* global L */
/* exported streetLayer, aerialLayer, nearestLongitude */

// Keep points in the same Leaflet world copy when a track crosses the date line.
function nearestLongitude(longitude, reference) {
  return longitude + 360 * Math.round((reference - longitude) / 360);
}

function streetLayer(maxZoom = 22) {
  return L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxNativeZoom: 19,
    maxZoom,
    attribution:
      '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
  });
}

const aerialCoverage = [
  {
    wms: "https://isk.geobasis-bb.de/mapproxy/dop20c/service/wms",
    layer: "bebb_dop20c",
    bounds: [
      [51.3063, 11.2291],
      [53.5727, 14.7702],
    ],
    attribution:
      "© GeoBasis-DE/LGB · © Geoportal Berlin · dl-de/by-2-0 (https://www.govdata.de/dl-de/by-2-0)",
  },
];

function aerialLayer(event, status) {
  const site = event?.array_reference ?? event?.reference;
  const source =
    event?.scouting?.aerial ??
    event?.aerial ??
    (site &&
      aerialCoverage.find((s) =>
        L.latLngBounds(s.bounds).contains([site.latitude, site.longitude]),
      ));
  if (
    !source?.layer ||
    !source.attribution ||
    !URL.canParse(source.wms) ||
    new URL(source.wms).protocol !== "https:"
  )
    return null;
  const credit = document.createElement("span");
  credit.textContent = source.attribution;
  return L.tileLayer
    .wms(source.wms, {
      layers: source.layer,
      format: "image/jpeg",
      maxNativeZoom: 19,
      maxZoom: 22,
      bounds: source.bounds,
      attribution: credit.innerHTML,
    })
    .on("tileerror", () => {
      status.textContent = "Aerial tile unavailable.";
    });
}
