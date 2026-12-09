/* global L, streetLayer, visibleInterval, nearestFraction */

// Track rows: latitude, continuous longitude, Unix UTC, star and Sun altitudes,
// signed limb illumination and illuminated disc percentage.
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
  circle;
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
function segments(rows, mag, from, to) {
  const parts = [];
  for (let i = 1; i < rows.length; i++) {
    const a = rows[i - 1],
      b = rows[i];
    let interval = field("observing").checked
      ? visibleInterval(a, b, { moon: mag, sun: -mag })
      : [0, 1];
    if (!interval) continue;
    let [lo, hi] = interval;
    const dt = b[2] - a[2];
    if (dt) {
      const f = (from - a[2]) / dt,
        g = (to - a[2]) / dt;
      lo = Math.max(lo, Math.min(f, g));
      hi = Math.min(hi, Math.max(f, g));
    } else if (a[2] < from || a[2] >= to) continue;
    if (lo >= hi) continue;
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
        start[4] + end[4] > 0 ? "1 6" : start[5] + end[5] > 0 ? "8 6" : null;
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
  return { row, km };
}

function choose(entry, row) {
  if (selected) {
    selected.tr.classList.remove("active");
    selected.lines.setStyle({ color: "#245f85" });
  }
  selected = entry;
  marker.clearLayers();
  const link = field("scout");
  link.hidden = !entry;
  if (!entry) {
    field("position").textContent =
      "Select a track for its local UTC, or click the map to find tracks within 100 km.";
    return;
  }
  const { star, limit } = entry;
  const [lat, lon, t, alt, sun, limb, lit] = row;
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
    "star " + alt.toFixed(0) + "°, Sun " + sun.toFixed(0) + "°",
    (limb < 0 ? "dark" : "bright") + " limb, " + Math.round(lit) + "% lit",
    ...flags,
  ].join(" · ");
  const event = {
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
    count +
    (count === 1 ? " track" : " tracks") +
    (circle ? " within 100 km" : "") +
    " · " +
    period;
  field("all-months").hidden =
    !circle || !month.value || month.options.length <= 2;
}

function rebuild() {
  choose(null);
  for (const e of entries) e.lines.remove();
  entries = [];
  const body = document.querySelector("tbody");
  const fragment = document.createDocumentFragment();
  const d = new Date(month.value + "-01T00:00:00Z");
  const from = month.value ? d.getTime() / 1000 : -Infinity;
  const to = month.value ? d.setUTCMonth(d.getUTCMonth() + 1) / 1000 : Infinity;
  for (const path of paths) {
    const star = survey.stars[path.star];
    const parts = segments(path.rows, star.magnitude, from, to);
    if (!parts.length) continue;
    const middle = parts[Math.floor(parts.length / 2)].rows;
    const pick = circle
      ? nearest(parts, circle.getLatLng())
      : { row: middle[Math.floor(middle.length / 2)] };
    if (pick.km > 100) continue;
    const tr = document.createElement("tr"),
      lines = L.featureGroup();
    const entry = { star, limit: path.limit, tr, lines };
    const date = iso(pick.row[2]).slice(0, 10);
    tr.insertCell().textContent =
      (month.value ? date.slice(8) : date) +
      " · " +
      iso(pick.row[2]).slice(11, 16);
    const button = document.createElement("button");
    button.textContent = star.identifiers[0];
    button.onclick = () => choose(entry, pick.row);
    tr.insertCell().append(button);
    if (circle) button.after(" · " + Math.round(pick.km) + " km");
    tr.insertCell().textContent = star.magnitude;
    tr.insertCell().textContent = path.limit;
    fragment.append(tr);
    for (const part of parts) {
      L.polyline(
        part.rows.map((r) => r.slice(0, 2)),
        {
          dashArray: part.dash,
          color: "#245f85",
          weight: star.magnitude <= 1.5 ? 4 : 2.5,
          bubblingMouseEvents: false,
          smoothFactor: 0,
        },
      )
        .bindTooltip(
          date + " · " + button.textContent + " · " + path.limit + " limit",
        )
        .on("click", (e) => choose(entry, nearest([part], e.latlng).row))
        .addTo(lines);
    }
    entries.push(entry);
  }
  body.replaceChildren(fragment);
  magnitude();
}
month.onchange = field("observing").onchange = rebuild;
field("all-months").onclick = () => {
  month.value = "";
  rebuild();
};
field("mag").oninput = magnitude;
function locationFilter(point) {
  circle?.remove();
  circle =
    point &&
    L.circle(point, {
      radius: 100000,
      interactive: false,
      fill: false,
      weight: 1,
      color: "#555",
    }).addTo(map);
  field("clear").disabled = !circle;
  rebuild();
}
map.on("click", (e) => locationFilter(e.latlng));
field("clear").onclick = () => locationFilter(null);
rebuild();
