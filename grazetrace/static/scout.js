/* global L, streetLayer, aerialLayer, trackProject, projectChanged, saveProject */

const {
  event: campaign,
  nodes,
  half,
  error,
} = JSON.parse(document.querySelector("#data").textContent);
const form = document.querySelector("#plan-stretch");
const button = form.querySelector("button");
const terrainModel = document.querySelector("#model");
const count = document.querySelector("#station-count");
const saveButton = document.querySelector("#save-project");
const map = L.map("map", { maxZoom: 22 });
const statusOutput = document.querySelector("output");
const streets = streetLayer()
  .addTo(map)
  .on("tileerror", () => {
    if (!statusOutput.textContent)
      statusOutput.textContent = "Some map tiles are unavailable.";
  });
const lights = L.tileLayer(
  "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_Black_Marble/default/2016-01-01/GoogleMapsCompatible_Level8/{z}/{y}/{x}.png",
  {
    maxNativeZoom: 8,
    maxZoom: 22,
    opacity: 0.75,
    attribution:
      '<a href="https://earthobservatory.nasa.gov/features/NightLights">NASA Black Marble 2016</a>',
  },
);
const layers = L.control
  .layers(
    { OpenStreetMap: streets },
    { "Regional night lights · 2016": lights },
    { collapsed: false },
  )
  .addTo(map);
const aerial = aerialLayer(campaign, statusOutput);
if (aerial) layers.addBaseLayer(aerial, "Aerial imagery");
lights.on("tileerror", () => {
  statusOutput.textContent = "Night-light imagery is unavailable.";
});
L.control.scale({ imperial: false }).addTo(map);
const points = nodes.map(([lat, lon]) =>
  L.latLng(
    lat,
    lon + 360 * Math.round((campaign.reference.longitude - lon) / 360),
  ),
);
L.polyline(points, { color: "#265972", weight: 4 }).addTo(map);
const stretch = L.polyline([], { color: "#ae4710", weight: 6 }).addTo(map);
const marker = L.circleMarker(points[0], {
  radius: 5,
  color: "white",
  fillColor: "#512708",
  fillOpacity: 1,
}).addTo(map);
const utc = (secs) => new Date(secs * 1000).toISOString().slice(11, 19);
L.circleMarker([campaign.reference.latitude, campaign.reference.longitude], {
  radius: 5,
  color: "#263d37",
  weight: 2,
  fillColor: "white",
  fillOpacity: 1,
})
  .addTo(map)
  .bindTooltip("Event search location");
for (let i = 10; i < nodes.length; i += 20) {
  L.tooltip({ permanent: true, direction: "top", className: "track-tick" })
    .setLatLng(points[i])
    .setContent(utc(nodes[i][2]))
    .addTo(map);
}
function interpolate(index) {
  const i = Math.min(nodes.length - 2, Math.floor(index));
  const fraction = index - i;
  const mix = (start, end) => start + fraction * (end - start);
  const [, , time, alt, az] = nodes[i];
  const [, , nextTime, nextAlt, nextAz] = nodes[i + 1];
  const turn = ((nextAz - az + 540) % 360) - 180;
  return [
    mix(points[i].lat, points[i + 1].lat),
    mix(points[i].lng, points[i + 1].lng),
    mix(time, nextTime),
    mix(alt, nextAlt),
    (az + fraction * turn + 360) % 360,
  ];
}
let selection;
function select(index) {
  selection = interpolate(index);
  const [lat, lon, secs, alt, az] = selection;
  marker.setLatLng([lat, lon]);
  const spread = half / (nodes[1][2] - nodes[0][2]);
  const lo = Math.max(0, index - spread),
    hi = Math.min(nodes.length - 1, index + spread);
  stretch.setLatLngs([
    interpolate(lo).slice(0, 2),
    ...points.slice(Math.ceil(lo), Math.ceil(hi)),
    interpolate(hi).slice(0, 2),
  ]);
  const date = new Date(secs * 1000).toISOString().slice(0, 10);
  document.querySelector("#loc").textContent =
    date +
    " " +
    utc(secs) +
    " UTC · " +
    lat.toFixed(4) +
    "°, " +
    marker.getLatLng().wrap().lng.toFixed(4) +
    "° · Star altitude " +
    alt.toFixed(1) +
    "°, azimuth " +
    az.toFixed(0) +
    "°";
}
function nearest(latlng) {
  const click = map.project(latlng);
  let best = Infinity;
  let index = 0;
  for (let i = 0; i < points.length - 1; i++) {
    const start = map.project(points[i]);
    const end = map.project(points[i + 1]);
    const onTrack = L.LineUtil.closestPointOnSegment(click, start, end);
    const distance = click.distanceTo(onTrack);
    if (distance < best) {
      best = distance;
      index = i + start.distanceTo(onTrack) / start.distanceTo(end);
    }
  }
  return index;
}
const mapOrigin = campaign.array_reference ?? campaign.reference;
map.setView([mapOrigin.latitude, mapOrigin.longitude], 9);
select(nearest(map.getCenter()));
map.panTo(marker.getLatLng(), { animate: false });
trackProject(
  () => [selection[0], selection[1], count.value, terrainModel.value],
  [
    selection[0],
    selection[1],
    count.defaultValue,
    terrainModel.querySelector("option[selected]")?.value ?? "auto",
  ],
);
form.oninput = projectChanged;
function selectStretch(point) {
  if (!button.disabled) {
    select(nearest(point));
    projectChanged();
  }
}
map.on("click", (e) => selectStretch(e.latlng));
document.querySelector("#select-centre").onclick = () =>
  selectStretch(map.getCenter());
function project() {
  const position = marker.getLatLng().wrap();
  const plan = {
    ...campaign,
    track_half_seconds: half,
    station_count: count.valueAsNumber,
    array_reference: {
      latitude: position.lat,
      longitude: position.lng,
      height: campaign.reference.height,
    },
  };
  delete plan.timeline_epoch;
  delete plan.stations;
  delete plan.active_station;
  delete plan.terrain_sha256;
  delete plan.terrain_error_sha256;
  plan.terrain = terrainModel.value === "global" ? "ldem_16.lbl" : "auto";
  return plan;
}
saveButton.onclick = async (e) => {
  if (form.reportValidity()) {
    form.inert = true;
    try {
      await saveProject(project(), statusOutput, e.currentTarget);
    } finally {
      form.inert = false;
    }
  }
};
document.querySelector("#update-star").onsubmit = (e) => {
  if (!form.reportValidity()) {
    e.preventDefault();
    return;
  }
  e.currentTarget.elements.plan.value = JSON.stringify(project());
};
form.onsubmit = () => {
  form.elements.plan.value = JSON.stringify(project());
  button.disabled = true;
  document.querySelector(".progress").textContent =
    terrainModel.value === "global"
      ? "Preparing the global terrain preview…"
      : "Preparing station predictions. A first download of local lunar terrain can take several minutes.";
};
saveButton.disabled = false;
button.disabled = false;
window.addEventListener("pageshow", () => {
  button.disabled = false;
  document.querySelector(".progress").textContent = "";
  statusOutput.textContent = error;
});
