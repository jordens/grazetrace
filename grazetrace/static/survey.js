/* global L, streetLayer, segmentInterval, nearestFraction */

// Track rows: latitude, continuous longitude, Unix UTC, star and Sun altitudes,
// signed cusp angle (degrees, positive dark), illuminated percentage and
// apparent gap to sunlight (arcminutes), Moon-centre altitude (degrees).
const field = (id) => document.getElementById(id);
const survey = JSON.parse(field("survey").textContent);
const paths = JSON.parse(field("paths").textContent).map(
  ({ star, limit, deltas }) => {
    const scale = survey.row_scale;
    const point = scale.map(() => 0);
    const rows = [];
    for (const delta of deltas) {
      for (let column = 0; column < point.length; column++)
        point[column] += delta[column];
      rows.push(point.map((value, column) => value / scale[column]));
    }
    return { star, limit, rows };
  },
);
const iso = (t) => new Date(t * 1000).toISOString();
const mix = (a, b, f) => a.map((v, i) => v + f * (b[i] - v));
const map = L.map("map", { preferCanvas: true });
streetLayer().addTo(map);
const [west, south, east, north] = survey.bbox;
map.fitBounds([
  [south, west],
  [north, east],
]);
const marker = L.layerGroup().addTo(map);
let entries = [],
  selected,
  selectedRow;
const month = field("month");
for (
  let d = new Date(survey.start.slice(0, 7) + "-01T00:00:00Z");
  d < new Date(survey.end + "Z");
  d.setUTCMonth(d.getUTCMonth() + 1)
) {
  const value = d.toISOString().slice(0, 7);
  month.add(new Option(value, value));
}
if (month.options.length > 1) month.selectedIndex = 1;

// Clip, then split at twilight and terminator crossings. Each polyline has
// one stroke style and retains its pickable positions at the clipped ends.
function segments(rows, ranges) {
  const parts = [];
  for (let i = 1; i < rows.length; i++) {
    const a = rows[i - 1],
      b = rows[i];
    const interval = segmentInterval(a, b, ranges);
    if (!interval || interval[0] === interval[1]) continue;
    const [lo, hi] = interval;
    const cuts = [lo, hi];
    for (const k of [4, 5]) {
      const f = -a[k] / (b[k] - a[k]);
      if (f > lo && f < hi) cuts.push(f);
    }
    cuts.sort((x, y) => x - y);
    for (let j = 1; j < cuts.length; j++) {
      const start = cuts[j - 1] === 0 ? a : mix(a, b, cuts[j - 1]),
        end = cuts[j] === 1 ? b : mix(a, b, cuts[j]);
      const style =
        start[4] + end[4] > 0 ? "1 6" : start[5] + end[5] < 0 ? "8 6" : null;
      const last = parts.at(-1);
      if (last?.dash === style && last.rows.at(-1) === start)
        last.rows.push(end);
      else parts.push({ dash: style, rows: [start, end] });
    }
  }
  return parts;
}

function nearest(parts, point) {
  let row,
    km = Infinity;
  for (const { rows } of parts)
    for (let i = 1; i < rows.length; i++) {
      const a = rows[i - 1],
        b = rows[i];
      const r = mix(a, b, nearestFraction(a, b, point, [0, 1]));
      const d = point.distanceTo(r.slice(0, 2)) / 1000;
      if (d < km) {
        row = r;
        km = d;
      }
    }
  return row;
}

function localCircumstances(tr, row) {
  const [, , utc, , sun, , , gap, moon] = row;
  tr.cells[0].textContent = iso(utc).slice(0, 16).replace("T", " ");
  tr.cells[4].textContent =
    gap < 1 ? Math.round(gap * 60) + "″" : gap.toFixed(1) + "′";
  tr.cells[5].textContent = Math.round(sun) + "°";
  tr.cells[6].textContent = Math.round(moon) + "°";
}

map.on("click", (event) => {
  const touch =
    event.originalEvent?.pointerType === "touch" ||
    event.originalEvent?.sourceCapabilities?.firesTouchEvents;
  let distance = touch ? 22 : 12;
  let hit;
  for (const entry of entries) {
    if (entry.tr.hidden) continue;
    entry.lines.eachLayer((line) => {
      const point = line.closestLayerPoint(event.layerPoint);
      if (point && point.distance <= distance) {
        hit = { entry, line, point };
        distance = point.distance;
      }
    });
  }
  if (hit)
    choose(
      hit.entry,
      nearest([hit.line.part], map.layerPointToLatLng(hit.point)),
    );
});

function choose(entry, row) {
  if (selected) {
    selected.tr.classList.remove("active");
    selected.lines.setStyle({ color: "#245f85" });
  }
  selected = entry;
  selectedRow = row;
  marker.clearLayers();
  const link = field("scout");
  link.hidden = !entry;
  if (!entry) {
    field("position").textContent = "Select a visible track for its local UTC.";
    return;
  }
  const { star, limit } = entry;
  const [lat, lon, t, , , limb, lit] = row;
  entry.row = row;
  localCircumstances(entry.tr, row);
  entry.tr.classList.add("active");
  entry.lines.setStyle({ color: "#b24709" }).bringToFront();
  const coords = L.latLng(lat, lon);
  L.circleMarker(coords, { radius: 4, color: "#993b05", interactive: false })
    .addTo(marker)
    .bindTooltip(iso(t).slice(11, 19) + " UTC", { permanent: true });
  const title = star.identifiers[0] + " · " + limit + " limit";
  const flags = [
    star.double && "multiple star",
    star.component,
    star.variable && "variable star",
  ].filter(Boolean);
  field("position").textContent = [
    title,
    iso(t).slice(0, 19).replace("T", " ") + " UTC",
    lat.toFixed(2) + "°, " + coords.wrap().lng.toFixed(2) + "°",
    (limb < 0 ? "bright" : "dark") +
      " limb (" +
      (limb > 0 ? "+" : "") +
      limb.toFixed(1) +
      "° from cusp), " +
      Math.round(lit) +
      "% lit",
    ...flags,
  ].join(" · ");
  const event = {
    generator: document.querySelector('meta[name="generator"]').content,
    title,
    epoch: iso(t),
    reference: { latitude: lat, longitude: coords.wrap().lng, height: 0 },
    star: {
      ...star,
      provenance: {
        provider: "CDS I/291 XZ80Q",
        sha256: survey.catalogue_sha256,
      },
    },
  };
  link.href =
    "data:application/json;charset=utf-8," +
    encodeURIComponent(JSON.stringify(event, null, 2));
  link.download =
    iso(t).slice(0, 10) + "-" + star.source.replace(" ", "-") + ".json";
}

function magnitude() {
  const max = field("mag").valueAsNumber;
  let count = 0;
  for (const entry of entries) {
    const show =
      entry.star.magnitude <= (Number.isFinite(max) ? max : survey.faintest);
    entry.tr.hidden = !show;
    if (show) {
      entry.lines.addTo(map);
      count++;
    } else {
      entry.lines.remove();
      if (entry === selected) choose(null);
    }
  }
  const period = month.value || "all months";
  field("count").textContent =
    count + (count === 1 ? " track" : " tracks") + " in view · " + period;
}

function numericCut(id, fallback) {
  const value = field(id).valueAsNumber;
  return Number.isFinite(value) ? value : fallback;
}

function rebuild() {
  // Keep the viewport in the calendar's longitude range when the basemap repeats.
  const center = map.getCenter();
  const turns = Math.round((center.lng - (west + east) / 2) / 360);
  if (turns) {
    map.setView([center.lat, center.lng - 360 * turns], map.getZoom(), {
      animate: false,
    });
    return;
  }
  const previous = selected?.path,
    previousRow = selectedRow;
  choose(null);
  for (const e of entries) e.lines.remove();
  entries = [];
  const body = document.querySelector("tbody");
  const fragment = document.createDocumentFragment();
  const d = new Date(month.value + "-01T00:00:00Z");
  const from = month.value ? d.getTime() / 1000 : -Infinity;
  const to = month.value ? d.setUTCMonth(d.getUTCMonth() + 1) / 1000 : Infinity;
  const bounds = map.getBounds();
  const glare = field("limb").value;
  const limb =
    glare === "bright" ? [-Infinity, 0] : [glare ? 0 : -Infinity, Infinity];
  const ranges = [
    [bounds.getSouth(), bounds.getNorth()],
    [bounds.getWest(), bounds.getEast()],
    [from, to],
    [numericCut("star-alt", 0), Infinity],
    [-Infinity, numericCut("sun", 90)],
    limb,
    [-Infinity, Infinity],
    [Number(glare) || 0, Infinity],
  ];
  for (const path of paths) {
    const star = survey.stars[path.star];
    const parts = segments(path.rows, ranges);
    if (!parts.length) continue;
    const pick = nearest(parts, map.getCenter());
    const tr = document.createElement("tr"),
      lines = L.featureGroup();
    const entry = { path, star, limit: path.limit, tr, lines, row: pick };
    const date = iso(pick[2]).slice(0, 10);
    for (let i = 0; i < 7; i++) tr.insertCell();
    localCircumstances(tr, pick);
    const button = document.createElement("button");
    button.textContent = star.identifiers[0];
    button.onclick = () => choose(entry, entry.row);
    tr.cells[1].append(button);
    tr.cells[2].textContent = star.magnitude;
    tr.cells[3].textContent = path.limit;
    fragment.append(tr);
    for (const part of parts) {
      const line = L.polyline(
        part.rows.map((r) => r.slice(0, 2)),
        {
          dashArray: part.dash,
          color: "#245f85",
          weight: star.magnitude <= 1.5 ? 4 : 2.5,
          smoothFactor: 0,
        },
      )
        .bindTooltip(
          date + " · " + button.textContent + " · " + path.limit + " limit",
        )
        .addTo(lines);
      line.part = part;
    }
    entries.push(entry);
    if (
      path === previous &&
      ranges.every(
        ([lo, hi], i) => previousRow[i] >= lo && previousRow[i] <= hi,
      )
    )
      choose(entry, previousRow);
  }
  body.replaceChildren(fragment);
  magnitude();
}
for (const id of ["month", "limb", "sun", "star-alt"])
  field(id).oninput = rebuild;
field("mag").oninput = magnitude;
map.on("moveend resize", rebuild);
rebuild();
