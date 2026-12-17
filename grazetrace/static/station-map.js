/* global L, addStationLayers, fileSlug, downloadFile, stationKml, stationWindow, saveProject, downloadProject */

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
function fitStations() {
  map.fitBounds(stations.map(stationPoint), { padding: [35, 25], maxZoom: 17 });
}
fitStations();
const tools = L.control({ position: "topleft" });
tools.onAdd = () => {
  const panel = document.getElementById("station-map-tools");
  L.DomEvent.disableClickPropagation(panel);
  panel.hidden = false;
  panel.querySelector("#array-view").onclick = fitStations;
  return panel;
};
tools.addTo(map);
L.control.scale({ imperial: false }).addTo(map);
addStationLayers(map, initial);

const stationPins = new Map();
const placementAxis = L.layerGroup().addTo(map);
let { transect, guide } = initial;
function drawPlacementAxis() {
  placementAxis.clearLayers();
  document.querySelector("#station-line-key").hidden =
    !transect || !guide?.station_parallels?.length;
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
  const scan = guide?.scan;
  const key = document.getElementById("scan-key");
  key.hidden = !scan;
  if (scan) {
    const path = scan.points.map(([lat, lon]) => localPoint(lat, lon));
    const projected = path.map((p) => map.project(p, 18));
    L.polyline(path, {
      interactive: false,
      smoothFactor: 0,
      opacity: 1,
      color: "white",
      weight: 4,
    }).addTo(placementAxis);
    L.polyline(path, {
      color: "#802568",
      className: "limb-scan",
      smoothFactor: 0,
      weight: 2.4,
      opacity: 1,
    })
      .addTo(placementAxis)
      .bindTooltip("", { sticky: true })
      .on("mousemove", ({ target, latlng }) => {
        const pointer = map.project(latlng, 18);
        let best = Infinity,
          seconds;
        for (let i = 1; i < path.length; i++) {
          const a = projected[i - 1],
            b = projected[i];
          const p = L.LineUtil.closestPointOnSegment(pointer, a, b);
          const distance = p.distanceTo(pointer);
          if (distance < best) {
            best = distance;
            const fraction = a.distanceTo(p) / (a.distanceTo(b) || 1);
            seconds =
              scan.points[i - 1][2] +
              fraction * (scan.points[i][2] - scan.points[i - 1][2]);
          }
        }
        const utc = new Date(
          Date.parse(scan.epoch) + Math.round(seconds * 10) * 100,
        );
        target.setTooltipContent(
          utc.toISOString().slice(0, 21).replace("T", " ") + " UTC",
        );
      });
    const direction = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][
      Math.round(scan.dark_bearing / 45) % 8
    ];
    key.textContent =
      "Plum line · lunar limb scan at " +
      scan.height_m.toFixed(1) +
      " m WGS84 · occulted toward " +
      direction;
  }
}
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
      { color: "#154e85", weight: 3, dashArray: "14 5 2 5" },
    )
      .addTo(corridorLayer)
      .bindTooltip("Smooth-Moon graze limit");
    document.querySelector("#track-key span").textContent =
      "The solid outline encloses the estimated band with at least " +
      value.minimum_crossings +
      " contacts from sampled cross-track cuts.";
  }
  drawTimes();
}
map.on("moveend", drawTimes);
drawCorridor(initial.corridor);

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
  const station = site
    ? "station-" + (fileSlug(site.name) || stations.indexOf(site) + 1) + "_"
    : "";
  downloadFile(
    blob,
    `${date}_${target}_${station}${latitude}-${longitude}_${suffix}`,
  );
}
if (eventPlan) {
  const kml = document.querySelector("#save-kml");
  kml.onclick = () =>
    download(
      stationKml(eventPlan, stations, guide, corridor),
      "station-map.kml",
    );
  const save = document.querySelector("#save-plan");
  save.onclick = editable
    ? () => saveProject(eventPlan, document.querySelector("#save-status"), save)
    : () => downloadProject(eventPlan);
}

const coordinates = document.getElementById("coordinates");
async function selectStation(site) {
  if (coordinates.closest("table").inert) return;
  map.panInside(stationPoint(site), { padding: [20, 20], animate: false });
  if (site.name !== active) {
    if (editing) await editing.select(site);
    else {
      active = site.name;
      drawStations();
    }
  }
}

function showStationSightline(station) {
  document.querySelector("#station-heading").textContent =
    "Station " + station.name;
  const link = document.querySelector("#station-link");
  const links = document.querySelector("#site-views");
  const osm = document.querySelector("#osm-link");
  links.replaceChildren(link, " · ", osm);
  link.textContent = "Directions to " + station.name + " in Google Maps";
  link.href =
    "https://www.google.com/maps/dir/?api=1&destination=" +
    encodeURIComponent(station.latitude + "," + station.longitude);
  osm.href =
    "https://www.openstreetmap.org/?" +
    new URLSearchParams({ mlat: station.latitude, mlon: station.longitude }) +
    "#map=18/" +
    station.latitude +
    "/" +
    station.longitude;
  sightLayer.clearLayers();
  const sight = station.sightline;
  const note = document.querySelector("#sightline");
  note.hidden = !sight;
  if (sight) {
    L.polyline([stationPoint(station), localPoint(...sight.end)], {
      color: "#3d6070",
      weight: 3,
      dashArray: "6 4",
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
      ? `Dashed sightline from the station · ${surface.margin < 0 && surface.point ? "red dot at mapped obstruction" : "mapped surface"} ${Math.abs(surface.margin).toFixed(1)}° ${surface.margin < 0 ? "above" : "below"} target at ${surface.distance} m.`
      : "Dashed sightline from the station toward the star.";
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
function showRoadCoverage() {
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
}

function drawStationPin(site) {
  const existing = stationPins.get(site.name);
  if (existing) {
    existing.setLatLng(stationPoint(site));
    existing.getElement().querySelector("b").textContent = labels[site.name];
    return;
  }
  const label = document.createElement("b");
  label.textContent = labels[site.name];
  const icon = L.divIcon({
    className: "station-pin",
    html: label,
    iconSize: [32, 32],
    iconAnchor: [16, 16],
  });
  const pin = L.marker(stationPoint(site), {
    icon,
    draggable: editable,
    title: site.name,
    autoPanOnFocus: false,
  }).addTo(map);
  stationPins.set(site.name, pin);
  const currentSite = () =>
    stations.find((station) => station.name === site.name);
  if (fixedStation) {
    const popup = document.createElement("div");
    const heading = document.createElement("strong");
    heading.textContent = "Station " + site.name;
    popup.append(heading);
    for (const detail of [
      site.latitude.toFixed(5) + "°, " + site.longitude.toFixed(5) + "°",
      stationWindow(initial.epoch, site),
    ].filter(Boolean))
      popup.append(document.createElement("br"), detail);
    pin.bindPopup(popup);
  } else pin.on("click", () => selectStation(currentSite()));

  if (editing)
    pin.on("dragend", async () => {
      const proposed = pin.getLatLng().wrap();
      await editing.move(currentSite(), proposed);
    });
}

function drawStationRow(site, named) {
  const row = coordinates.insertRow();
  row.dataset.station = site.name;
  const nameCell = row.insertCell();
  if (fixedStation) {
    nameCell.textContent = labels[site.name];
  } else {
    const link = document.createElement("a");
    link.href = "#site=" + encodeURIComponent(site.name);
    link.textContent = labels[site.name];
    link.onclick = async (e) => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      await selectStation(site);
      coordinates
        .querySelector("tr[aria-current] a")
        ?.focus({ preventScroll: true });
    };
    nameCell.append(link);
    row.onclick = (event) => {
      if (
        event.target.closest("a, button") ||
        !window.getSelection().isCollapsed ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        event.altKey
      )
        return;
      link.click();
    };
  }

  if (named)
    row.insertCell().textContent =
      labels[site.name] === site.name ? "—" : site.name;
  for (const name of ["offset", "latitude", "longitude", "surface", "height"])
    row.insertCell().dataset.coordinate = name;
  if (editing) {
    const cell = row.insertCell();
    cell.className = "screen-only";
    if (site.name === active && stations.length > 1) {
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Remove";
      remove.setAttribute("aria-label", "Remove station " + site.name);
      remove.onclick = () => editing.remove(site.name);
      cell.append(remove);
    }
  }
  updateApertureRow(row, site);
}

function updateApertureRow(row, site) {
  row.querySelector('[data-coordinate="offset"]').textContent = Number.isFinite(
    site.offset,
  )
    ? site.offset.toFixed(0)
    : "—";
  for (const key of ["latitude", "longitude"])
    row.querySelector(`[data-coordinate="${key}"]`).textContent =
      site[key].toFixed(5);
  showTerrainHeight(
    row.querySelector('[data-coordinate="surface"]'),
    site.mapped_surface,
  );
  row.querySelector('[data-coordinate="height"]').textContent = Number.isFinite(
    site.height,
  )
    ? site.height.toFixed(1)
    : "—";
}

function highlightStation(name = active) {
  for (const group of document.querySelectorAll(
    "#coordinates tr, #contacts tbody",
  )) {
    if (group.dataset.station === name)
      group.setAttribute("aria-current", "true");
    else group.removeAttribute("aria-current");
  }
  for (const [station, pin] of stationPins)
    pin.getElement().classList.toggle("active", station === name);
}

function showStationPosition(site, pan = false) {
  const point = stationPoint(site);
  stationPins.get(site.name).setLatLng(point);
  if (pan) map.panInside(point, { padding: [20, 20], animate: false });
  const row = [...coordinates.rows].find(
    (row) => row.dataset.station === site.name,
  );
  updateApertureRow(row, site);
}

function drawStations() {
  for (const [name, pin] of stationPins) {
    if (stations.some((site) => site.name === name)) continue;
    pin.remove();
    stationPins.delete(name);
  }

  showRoadCoverage();
  const selected =
    stations.find((s) => s.name === active) ||
    stations[Math.floor(stations.length / 2)];
  showStationSightline(selected);
  editing?.displayStation(selected);
  coordinates.replaceChildren();
  const named = stations.some((site) => labels[site.name] !== site.name);
  document.querySelector("#station-name-column").hidden = !named;
  for (const site of stations) {
    drawStationPin(site);
    drawStationRow(site, named);
  }
  highlightStation();
}

function showTerrainHeight(cell, surface) {
  cell.textContent = surface
    ? [surface.height.toFixed(1), surface.dataset].filter(Boolean).join(" · ")
    : "—";
}

function allowStationDrag(allowed) {
  for (const pin of stationPins.values()) {
    if (allowed) pin.dragging.enable();
    else pin.dragging.disable();
  }
}

function showPrediction(result) {
  ({ stations, labels, active, event: eventPlan, transect, guide } = result);
  drawStations();
  drawPlacementAxis();
  drawCorridor(result.corridor);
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
  if (editing)
    map.on("click", (event) => editing.placeOnMap(event.latlng.wrap()));
  drawStations();
  if (!fixedStation) {
    window.addEventListener("hashchange", focusSite);
    focusSite();
  }
}
if (!editable) startStationView();

export {
  initial,
  startStationView,
  showPrediction,
  download,
  highlightStation,
  showStationPosition,
  allowStationDrag,
};
