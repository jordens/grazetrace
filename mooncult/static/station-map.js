const initial = JSON.parse(document.getElementById("map-data").textContent);
const { roads, editable } = initial;
let { stations, labels, active, event: eventPlan } = initial;
const fixedStation = !editable && active != null;
const map = L.map("map", { scrollWheelZoom: true, maxZoom: 22 });
// Draw the regional geometry in the same Leaflet world copy at the date line.
function localPoint(lat, lon) {
  const origin = eventPlan?.reference.longitude ?? stations[0].longitude;
  return [lat, lon + 360 * Math.round((origin - lon) / 360)];
}
function stationPoint(site) {
  return localPoint(site.latitude, site.longitude);
}
map.fitBounds(stations.map(stationPoint), { padding: [35, 25], maxZoom: 17 });
L.control.scale({ imperial: false }).addTo(map);
const offline = L.layerGroup();
map.createPane("offlineMap").style.zIndex = 350;
const renderer = L.canvas({ pane: "offlineMap" });
const styles = {
  land_use: ["Fields", "#e7ddb7", "#cfc39a"],
  land: ["Woodland", "#a9c99a", "#7d9e71"],
  water: ["Water", "#9dcbdf", "#508fae"],
  building: ["Buildings", "#cbb4ab", "#92796f"],
};
const key = document.querySelector("#offline-key");
const hasLandmarks = Object.keys(initial.landmarks).length > 0;
for (const [kind, collection] of Object.entries(initial.landmarks)) {
  const [label, fill, stroke] = styles[kind];
  L.geoJSON(collection, {
    pane: "offlineMap",
    renderer,
    style: {
      color: stroke,
      weight: kind === "water" ? 1.5 : 0.8,
      opacity: 1,
      fillColor: fill,
      fillOpacity: 0.9,
    },
    onEachFeature(feature, layer) {
      const { name, class: detail } = feature.properties;
      const text = document.createElement("span");
      text.textContent = [
        name,
        detail?.replaceAll("_", " ") ||
          (kind === "building" ? "Building" : label),
      ]
        .filter(Boolean)
        .join(" · ");
      layer.bindTooltip(text);
    },
  }).addTo(offline);
  const item = document.createElement("span");
  const swatch = document.createElement("i");
  swatch.style.backgroundColor = fill;
  swatch.style.borderColor = stroke;
  item.append(swatch, label);
  key.append(item);
}
offline.on("add remove", (e) => {
  key.hidden = e.type === "remove" || !hasLandmarks;
});
if (roads) {
  L.geoJSON(roads, {
    pane: "offlineMap",
    renderer,
    style(feature) {
      const { subtype, class: kind } = feature.properties;
      if (subtype === "rail")
        return { color: "#636573", weight: 2, dashArray: "8 3 2 3" };
      if (subtype === "water")
        return { color: "#4982a1", weight: 2, dashArray: "6 4" };
      if (kind === "track")
        return { color: "#897252", weight: 2, dashArray: "5 3" };
      if (["path", "footway", "cycleway", "bridleway", "steps"].includes(kind))
        return { color: "#796e59", weight: 1.6, dashArray: "2 3" };
      return { color: "#a78f70", weight: 2.5 };
    },
    onEachFeature(feature, layer) {
      const { name, subtype, class: kind } = feature.properties;
      const description =
        subtype === "rail"
          ? "Railway"
          : kind && kind !== "unknown"
            ? kind.replaceAll("_", " ")
            : subtype;
      if (name || description) {
        const label = document.createElement("span");
        label.textContent = [name, description].filter(Boolean).join(" · ");
        layer.bindTooltip(label);
      }
    },
  }).addTo(offline);
}
if (roads || hasLandmarks) {
  const credit = document
    .querySelector("#offline-attribution")
    .innerHTML.trim();
  offline.getAttribution = () => credit;
}
const status = document.getElementById("map-status");
if (location.protocol === "http:" || location.protocol === "https:") {
  const osm = streetLayer().addTo(map);
  osm.on("tileerror", () => {
    status.textContent = roads
      ? "Some street tiles are unavailable. Offline roads are available in Layers."
      : "Some street tiles are unavailable.";
  });
  const layers = L.control
    .layers({ OpenStreetMap: osm }, {}, { collapsed: false })
    .addTo(map);
  if (roads || hasLandmarks)
    layers.addBaseLayer(offline, "Offline station area");
  const aerial = aerialLayer(eventPlan, status);
  if (aerial) layers.addBaseLayer(aerial, "Aerial imagery");
  else if (!roads && !hasLandmarks) layers.remove();
  map.on("baselayerchange", () => {
    status.textContent = "";
  });
} else {
  offline.addTo(map);
  if (!roads && !hasLandmarks)
    status.textContent =
      "Station overlay only. Open this sheet over HTTP for the street map.";
}
if (initial.missing_landmarks.length) {
  const note = document.createElement("p");
  note.textContent =
    "Offline layers unavailable: " + initial.missing_landmarks.join(", ") + ".";
  key.after(note);
}
const stationPins = L.layerGroup().addTo(map);
const placementAxis = L.layerGroup().addTo(map);
let { transect, guide } = initial;
function drawPlacementAxis() {
  placementAxis.clearLayers();
  if (!transect) return;
  const style = { color: "#476760", weight: 2, interactive: false };
  const points = guide
    ? guide.points.map((point) => localPoint(...point))
    : transect.map(stationPoint);
  L.polyline(points, style).addTo(placementAxis);
  if (guide?.origin)
    L.circleMarker(localPoint(...guide.origin), {
      radius: 5,
      color: "#263d37",
      weight: 2,
      fillColor: "white",
      fillOpacity: 1,
    })
      .addTo(placementAxis)
      .bindTooltip("Campaign origin · 0 m");
  const zeroIndex = guide?.offsets.indexOf(0) ?? -1;
  if (zeroIndex >= 0) {
    L.circleMarker(points[zeroIndex], {
      radius: 3,
      color: "white",
      weight: 1.5,
      fillColor: "#263d37",
      fillOpacity: 1,
      interactive: false,
    })
      .addTo(placementAxis)
      .bindTooltip("0 m", {
        permanent: true,
        direction: "bottom",
        className: "track-time",
      });
  }
  if (guide?.band.length) {
    const [a, b] = guide.band.map((m) => guide.offsets.indexOf(m));
    L.polyline(points.slice(a, b + 1), {
      ...style,
      weight: 4,
      opacity: 0.6,
    }).addTo(placementAxis);
  }
  for (const line of guide?.station_parallels ?? [])
    L.polyline(
      line.map((p) => localPoint(...p)),
      { color: "#476760", weight: 1.5, dashArray: "6 4", interactive: false },
    ).addTo(placementAxis);
}
map.on("zoomend", drawPlacementAxis);
drawPlacementAxis();

const sightLayer = L.layerGroup().addTo(map);
const corridorLayer = L.layerGroup().addTo(map);
const tickLayer = L.layerGroup().addTo(map);
let corridor;
function drawTimes() {
  tickLayer.clearLayers();
  if (!corridor) return;
  const nodes = corridor.nodes;
  const inset = L.point(38, 28);
  const bounds = L.bounds(inset, map.getSize().subtract(inset));
  const segments = [];
  for (let i = 1; i < nodes.length; i++) {
    const a = map.latLngToContainerPoint(nodes[i - 1].centre);
    const b = map.latLngToContainerPoint(nodes[i].centre);
    const length = a.distanceTo(b);
    if (!length) continue;
    const clipped = L.LineUtil.clipSegment(a, b, bounds);
    if (!clipped) continue;
    const start = Date.parse(nodes[i - 1].epoch),
      end = Date.parse(nodes[i].epoch);
    const [p, q] = clipped;
    segments.push({
      p,
      q,
      start: start + ((end - start) * a.distanceTo(p)) / length,
      end: start + ((end - start) * a.distanceTo(q)) / length,
    });
  }
  if (!segments.length) return;
  const first = segments[0],
    last = segments.at(-1);
  // Two separated clocks show direction and pace at regional scale.
  const longest = segments.reduce((a, b) =>
    a.end - a.start >= b.end - b.start ? a : b,
  );
  let labels =
    last.end - first.start >= 30000 && first.p.distanceTo(last.q) >= 200
      ? [
          [first.p, first.start],
          [last.q, last.end],
        ]
      : [
          [
            longest.p.add(longest.q).divideBy(2),
            (longest.start + longest.end) / 2,
          ],
        ];
  const epoch = Date.parse(initial.epoch);
  const crossing = segments.find(
    (s) => s.start <= epoch && epoch <= s.end && s.end > s.start,
  );
  if (crossing) {
    const { p, q, start, end } = crossing;
    const zero = p.add(
      q.subtract(p).multiplyBy((epoch - start) / (end - start)),
    );
    const other = [
      [first.p, first.start],
      [last.q, last.end],
    ].sort((a, b) => zero.distanceTo(b[0]) - zero.distanceTo(a[0]))[0];
    labels = [[zero, epoch]];
    if (zero.distanceTo(other[0]) >= 140 && Math.abs(other[1] - epoch) >= 1000)
      labels.push(other);
  }
  for (const [pixel, t] of labels) {
    const point = map.containerPointToLatLng(pixel);
    const circle = L.circleMarker(point, {
      radius: 2,
      color: "#305f78",
      interactive: false,
    }).addTo(tickLayer);
    const seconds = (t - epoch) / 1000;
    const label =
      seconds === 0
        ? "0"
        : (seconds > 0 ? "+" : "−") +
          (Math.abs(seconds) < 1
            ? Number(Math.abs(seconds).toPrecision(1))
            : Math.round(Math.abs(seconds)));
    circle.bindTooltip(label + " s", {
      permanent: true,
      direction: "top",
      className: "track-time",
    });
  }
}
function drawCorridor(value) {
  corridor = value?.nodes.length ? value : null;
  corridorLayer.clearLayers();
  document.querySelector("#track-tools").hidden = false;
  document.querySelector("#track-view").hidden = !corridor;
  document.querySelector("#track-key").hidden = !corridor;
  document.querySelector("#corridor-status").textContent = value?.reason
    ? "Regional graze limit unavailable. " + value.reason
    : "";
  if (corridor) {
    const nodes = value.nodes.map((n) => ({
      ...n,
      centre: localPoint(...n.centre),
      low: localPoint(...n.low),
      high: localPoint(...n.high),
    }));
    corridor = { ...value, nodes };
    const outline = [
      ...nodes.map((n) => n.low),
      ...nodes.map((n) => n.high).reverse(),
    ];
    for (const [color, weight] of [
      ["#fff", 4],
      ["#24566b", 2],
    ])
      L.polygon(outline, {
        color,
        weight,
        opacity: 1,
        fill: false,
        interactive: false,
      }).addTo(corridorLayer);
    L.polyline(
      nodes.map((n) => n.centre),
      { color: "#305f78", weight: 1.6, dashArray: "6 5", interactive: false },
    ).addTo(corridorLayer);
    document.querySelector("#track-view").textContent =
      "Graze limit · " + Math.round(value.length_km) + " km";
    document.querySelector("#track-key").textContent =
      "The dashed graze limit joins sites where the star just grazes the smooth reference Moon. " +
      "The outline estimates the band with at least " +
      value.minimum_crossings +
      " contacts from sampled cross-track cuts.";
  }
  drawTimes();
}
map.on("moveend", drawTimes);
document.querySelector("#track-view").onclick = () =>
  map.fitBounds(
    corridor.nodes.flatMap((n) => [n.low, n.centre, n.high]),
    { padding: [35, 30] },
  );
document.querySelector("#array-view").onclick = () =>
  map.fitBounds(stations.map(stationPoint), { padding: [35, 25], maxZoom: 17 });
drawCorridor(initial.corridor);

function plan() {
  return stationProject(eventPlan, stations, active);
}

function fileSlug(text) {
  return text
    .normalize("NFC")
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, "-")
    .slice(0, 60)
    .replace(/^-+|-+$/g, "");
}
function download(blob, suffix, site) {
  const date = eventPlan.epoch.slice(0, 10);
  const target = fileSlug(eventPlan.title.split(" · ")[0]) || "graze";
  const centre = site
    ? L.latLng(stationPoint(site)).wrap()
    : L.latLngBounds(stations.map(stationPoint)).getCenter().wrap();
  const latitude =
    Math.abs(centre.lat).toFixed(3) + (centre.lat < 0 ? "S" : "N");
  const longitude =
    Math.abs(centre.lng).toFixed(3) + (centre.lng < 0 ? "W" : "E");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  const station = site
    ? "station-" + (fileSlug(site.name) || stations.indexOf(site) + 1) + "_"
    : "";
  link.download = `${date}_${target}_${station}${latitude}-${longitude}_${suffix}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
if (eventPlan) {
  const kml = document.querySelector("#save-kml");
  kml.onclick = () =>
    download(
      stationKml(eventPlan.title, stations, guide, corridor),
      "station-map.kml",
    );
  const save = document.querySelector("#save-plan");
  save.onclick = editable
    ? () => saveProject(plan(), document.querySelector("#edit-status"), save)
    : () => downloadProject(plan());
}

const coordinates = document.getElementById("coordinates");
async function selectStation(site) {
  if (coordinates.closest("table").inert) return;
  if (site.name !== active) {
    if (editing) await editing.select(site);
    else {
      active = site.name;
      drawStations();
    }
  }
  if (site.name === active)
    map.panInside(stationPoint(site), { padding: [20, 20], animate: false });
}

function showStationSightline(station) {
  document.querySelector("#station-heading").textContent =
    "Station " + station.name;
  const link = document.querySelector("#station-link");
  const links = document.querySelector("#site-views");
  links.replaceChildren(link);
  link.href =
    "https://www.google.com/maps/search/?api=1&query=" +
    encodeURIComponent(station.latitude + "," + station.longitude);
  sightLayer.clearLayers();
  const sight = station.sightline;
  const note = document.querySelector("#sightline");
  note.hidden = !sight?.surface;
  if (sight) {
    L.polyline([stationPoint(station), localPoint(...sight.end)], {
      color: "#3d6070",
      weight: 3,
      dashArray: "5 4",
      interactive: false,
    }).addTo(sightLayer);
    const surface = sight.surface;
    if (surface?.margin < 0 && surface.point) {
      L.circleMarker(localPoint(...surface.point), {
        radius: 5,
        color: "#fff",
        weight: 2,
        fillColor: "#a33b13",
        fillOpacity: 1,
      })
        .addTo(sightLayer)
        .bindTooltip("Mapped obstruction");
    }
    note.textContent = surface
      ? `${surface.margin < 0 && surface.point ? "Red dot · mapped obstruction" : "Mapped surface"} ${Math.abs(surface.margin).toFixed(1)}° ${surface.margin < 0 ? "above" : "below"} target at ${surface.distance} m.`
      : "";
    const location = { lat: station.latitude, lng: station.longitude };
    const azimuth = sight.azimuth[1].toFixed(2),
      altitude = sight.altitude[1].toFixed(2);
    if (eventPlan?.timeline_epoch && station.window) {
      const middle = (station.window[0] + station.window[1]) / 2;
      const second = Math.round(
        Date.parse(eventPlan.timeline_epoch) / 1000 + middle,
      );
      if (Number.isFinite(second))
        location.date = new Date(second * 1000)
          .toISOString()
          .replace(".000Z", "Z");
    }
    function addView(label, base, parameters) {
      const link = document.createElement("a");
      link.href = base + new URLSearchParams({ ...location, ...parameters });
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = label;
      links.append(" · ", link);
    }
    if (Math.abs(station.latitude) <= 85) {
      addView("Terrain horizon in PeakFinder", "https://www.peakfinder.com/?", {
        name: "Station " + station.name,
        azi: azimuth,
        alt: Math.max(-25, Math.min(25, Math.round(sight.altitude[1]))),
        fov: "62",
        cfg: "esmr",
        teleazi: azimuth,
        telealt: altitude,
        ...(Number.isFinite(station.height_above_ground_m)
          ? { off: Math.round(station.height_above_ground_m) }
          : {}),
      });
    }
    if (location.date) {
      addView("Finder field in Stellarium", "https://stellarium-web.org/?", {
        az: azimuth,
        alt: altitude,
        fov: "4",
        elev: station.height,
      });
    }
  }
}

let editing;
function drawStations() {
  stationPins.clearLayers();
  editing?.updateButtons(stations.length, active);

  const coverage = document.querySelector("#road-coverage");
  const box = initial.road_extent;
  const outside = box
    ? stations.filter(
        (s) =>
          s.latitude < box.ymin ||
          s.latitude > box.ymax ||
          s.longitude < box.xmin ||
          s.longitude > box.xmax,
      )
    : [];
  if (outside.length)
    coverage.textContent =
      "Outside the road extract extent: " +
      outside.map((s) => s.name).join(", ") +
      ".";
  else if (initial.road_error) coverage.textContent = initial.road_error;
  else if (!roads && editable)
    coverage.textContent = "Export prepares offline roads for these stations.";
  else coverage.textContent = "";
  showStationSightline(
    stations.find((s) => s.name === active) ||
      stations[Math.floor(stations.length / 2)],
  );
  coordinates.replaceChildren();
  document.querySelector("#surface-height-note").hidden = !stations.some(
    (site) => isGlobalSurface(site.mapped_surface),
  );
  const named = stations.some((site) => labels[site.name] !== site.name);
  document.querySelector("#station-name-column").hidden = !named;
  for (const site of stations) {
    const label = document.createElement("b");
    label.textContent = labels[site.name];
    const icon = L.divIcon({
      className: "station-pin" + (site.name === active ? " active" : ""),
      html: label,
      iconSize: [32, 32],
      iconAnchor: [16, 16],
    });
    const pin = L.marker(stationPoint(site), {
      icon,
      draggable: editable,
      interactive: !fixedStation,
      keyboard: !fixedStation,
      title: site.name,
      autoPanOnFocus: false,
    }).addTo(stationPins);
    if (!fixedStation) pin.on("click", () => selectStation(site));

    if (editing)
      pin.on("dragend", () => editing.move(site, pin.getLatLng().wrap()));

    const row = coordinates.insertRow();
    const nameCell = row.insertCell();
    if (fixedStation) {
      nameCell.textContent = labels[site.name];
      if (site.name === active) nameCell.setAttribute("aria-current", "true");
    } else {
      const link = document.createElement("a");
      link.href = "#site=" + encodeURIComponent(site.name);
      link.textContent = labels[site.name];
      if (site.name === active) link.setAttribute("aria-current", "true");
      link.onclick = async (e) => {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        await selectStation(site);
        coordinates
          .querySelector("a[aria-current]")
          ?.focus({ preventScroll: true });
      };
      nameCell.append(link);
    }

    if (named)
      row.insertCell().textContent =
        labels[site.name] === site.name ? "—" : site.name;
    if (editing) editing.fillCells(row, site);
    else {
      for (const value of [site.latitude, site.longitude])
        row.insertCell().textContent = value.toFixed(5);
      const surface = row.insertCell();
      showTerrainHeight(surface, site.mapped_surface);
      const aperture = row.insertCell();
      aperture.textContent = apertureLabel(site);
      aperture.title = site.height_source ?? "";
    }
  }
}

function isGlobalSurface(surface) {
  return surface?.source?.startsWith("Copernicus GLO-90");
}
function showTerrainHeight(cell, surface) {
  const source = surface?.source ?? "";
  const label = source.match(/\b(?:GLO-90|DGM\d+)\b/i)?.[0] ?? source;
  cell.textContent = surface
    ? [surface.height.toFixed(1), label].filter(Boolean).join(" · ")
    : "—";
  cell.title = source;
}
function apertureBasis(site) {
  return site.height_source === "reference" ? " (event reference)" : "";
}
function apertureLabel(site) {
  return (
    (Number.isFinite(site.height) ? site.height.toFixed(1) : "—") +
    apertureBasis(site)
  );
}

function showPrediction(result, fitArray) {
  ({ stations, labels, active, event: eventPlan, transect, guide } = result);
  drawPlacementAxis();
  drawCorridor(result.corridor);
  if (fitArray)
    map.fitBounds(stations.map(stationPoint), {
      padding: [35, 25],
      maxZoom: 17,
    });
}

function focusSite() {
  const request = new URLSearchParams(location.hash.slice(1)).get("site");
  if (!request) return;
  const site = stations.find(
    (point) => point.name === request || "0," + point.name === request,
  );
  if (site) {
    selectStation(site);
    map.setView(stationPoint(site), 19);
    map.getContainer().scrollIntoView({ block: "center" });
  }
}

function startStationView(controls) {
  editing = controls;
  drawStations();
  if (!fixedStation) {
    window.addEventListener("hashchange", focusSite);
    focusSite();
  }
}
if (!editable) startStationView();

export {
  startStationView,
  showPrediction,
  drawStations,
  download,
  plan,
  localPoint,
  apertureBasis,
  showTerrainHeight,
  map,
  stationPins,
  guide,
};
