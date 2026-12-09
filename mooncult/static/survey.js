// Standalone survey map. Each row carries lat, lon, Unix UTC, target and Sun
// altitude, signed limb illumination and illuminated disc percentage.
const field = (id) => document.getElementById(id);
const survey = JSON.parse(field("survey").textContent);
const paths = JSON.parse(field("paths").textContent);
const utc = (seconds) => new Date(seconds * 1000).toISOString();
const interpolate = (a, b, f) => a.map((v, i) => v + f * (b[i] - v));
const map = L.map("map", { preferCanvas: true });
streetLayer().addTo(map);
const [west, south, east, north] = survey.bbox;
map.fitBounds([
  [south, west],
  [north, east],
]);
const tracks = L.layerGroup().addTo(map),
  selection = L.layerGroup().addTo(map);
let matches, selected, origin, circle;
const months = field("month");
for (
  let d = new Date(survey.start.slice(0, 7) + "-01T00:00:00Z");
  d < new Date(survey.end + "Z");
  d.setUTCMonth(d.getUTCMonth() + 1)
) {
  const month = d.toISOString().slice(0, 7);
  months.add(new Option(month, month));
}
if (months.options.length > 2) months.selectedIndex = 1;

function save(name, text, type) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function choose(match, row) {
  const { path, number, tr } = match;
  selected?.tr.removeAttribute("aria-selected");
  selected = match;
  tr.setAttribute("aria-selected", "true");
  selection.clearLayers();
  for (const part of match.parts)
    L.polyline(
      part.map((r) => r.slice(0, 2)),
      { color: "#bb4b10", interactive: false },
    ).addTo(selection);
  L.circleMarker(row.slice(0, 2), { radius: 5, color: "#a43d08" }).addTo(
    selection,
  );
  for (const part of match.parts) {
    for (let i = 1; i < part.length; i++) {
      const a = part[i - 1],
        b = part[i];
      const t = Math.ceil(a[2] / 600) * 600;
      if (t >= b[2]) continue;
      const tick = interpolate(a, b, (t - a[2]) / (b[2] - a[2]));
      L.circleMarker(tick.slice(0, 2), { radius: 3, color: "#bb4b10" })
        .addTo(selection)
        .bindTooltip(utc(t).slice(11, 16) + " UTC", { permanent: true });
    }
  }
  const [lat, longitude, time, alt, sun, limb, lit] = row;
  const lon = L.latLng(lat, longitude).wrap().lng;
  field("position").textContent =
    `#${number} · ${path.star.identifiers.join(" · ")} · ${path.limit} limit · ${utc(time).slice(0, 19)} UTC · ${lat.toFixed(3)}°, ${lon.toFixed(3)}° · star ${alt.toFixed(1)}°, Sun ${sun.toFixed(1)}° · ${limb < 0 ? "dark" : "bright"} limb · ${lit.toFixed(0)}% lit`;
  field("scout").disabled = false;
  field("scout").onclick = () => {
    const star = {
      ...path.star,
      provenance: {
        provider: "CDS I/291 XZ80Q",
        sha256: survey.catalogue_sha256,
      },
    };
    const event = {
      title: star.identifiers[0] + " · " + path.limit + " limit",
      epoch: utc(time),
      star,
      reference: { latitude: lat, longitude: lon, height: 0 },
    };
    save(
      utc(time).slice(0, 10) + "-" + star.source.replace(" ", "-") + ".json",
      JSON.stringify(event, null, 2),
      "application/json",
    );
  };
}

function pieces(rows, cuts) {
  const result = [];
  for (let i = 1; i < rows.length; i++) {
    const a = rows[i - 1],
      b = rows[i];
    let lo = 0,
      hi = 1;
    for (const [k, min, max] of cuts) {
      if (a[k] === b[k]) {
        if (a[k] < min || a[k] > max) hi = -1;
      } else {
        const f = (min - a[k]) / (b[k] - a[k]),
          g = (max - a[k]) / (b[k] - a[k]);
        lo = Math.max(lo, Math.min(f, g));
        hi = Math.min(hi, Math.max(f, g));
      }
    }
    if (hi <= lo) continue;
    const start = lo === 0 ? a : interpolate(a, b, lo),
      end = hi === 1 ? b : interpolate(a, b, hi);
    if (result.at(-1)?.at(-1) !== start) result.push([start]);
    result.at(-1).push(end);
  }
  return result;
}

function draw() {
  tracks.clearLayers();
  selection.clearLayers();
  selected = null;
  matches = [];
  if (circle) circle.remove();
  if (origin)
    circle = L.circle(origin, {
      radius: 1000 * field("radius").value,
      interactive: false,
      fill: false,
    }).addTo(map);
  field("clear").hidden = !origin;
  field("scout").disabled = true;
  field("position").textContent =
    "Select a track on the map or in the calendar.";
  const tbody = document.querySelector("tbody");
  tbody.replaceChildren();
  const cuts = [
    [3, +field("alt").value, 90],
    [4, -90, +field("sun").value],
    [6, 0, +field("lit").value],
  ];
  if (field("dark").checked) cuts.push([5, -1, 0]);
  if (months.value) {
    const d = new Date(months.value + "-01T00:00:00Z"),
      start = d.getTime() / 1000;
    d.setUTCMonth(d.getUTCMonth() + 1);
    cuts.push([2, start, d.getTime() / 1000]);
  }
  paths.forEach((path, index) => {
    if (path.star.magnitude > +field("mag").value) return;
    if (
      months.value &&
      (utc(path.rows[0][2]).slice(0, 7) > months.value ||
        utc(path.rows.at(-1)[2]).slice(0, 7) < months.value)
    )
      return;
    const m = path.star.magnitude;
    const parts = pieces(
      path.rows,
      field("observing").checked ? [...cuts, [3, m, 90], [4, -90, -m]] : cuts,
    );
    if (!parts.length) return;
    let chosen = parts[0][Math.floor(parts[0].length / 2)],
      km = Infinity;
    if (origin) {
      for (const part of parts)
        for (let i = 1; i < part.length; i++) {
          const a = part[i - 1],
            b = part[i];
          const local = L.latLng(
            origin.lat,
            origin.lng + 360 * Math.round((a[1] - origin.lng) / 360),
          );
          const row = interpolate(a, b, nearestFraction(a, b, local, [0, 1]));
          const distance = origin.distanceTo(row.slice(0, 2)) / 1000;
          if (distance < km) {
            km = distance;
            chosen = row;
          }
        }
      if (km > +field("radius").value) return;
    }
    const tr = tbody.insertRow(),
      number = index + 1,
      match = { path, number, tr, parts };
    matches.push(match);
    const start = parts[0][0],
      end = parts.at(-1).at(-1);
    const button = document.createElement("button");
    button.textContent = "#" + number;
    button.onclick = () => choose(match, chosen);
    tr.insertCell().append(button);
    for (const v of [
      utc(start[2]).slice(0, 10),
      utc(start[2]).slice(11, 16) + "–" + utc(end[2]).slice(11, 16),
      path.star.identifiers[0],
      path.star.magnitude,
      path.limit,
      Math.round(start[6]) + "%",
      origin ? km.toFixed(0) + " km" : "—",
      [
        path.star.double && "double " + path.star.double,
        path.star.component,
        path.star.variable && "variable " + path.star.variable,
      ]
        .filter(Boolean)
        .join(" · "),
    ])
      tr.insertCell().textContent = v;
    for (const part of parts) {
      let group = [];
      function stroke(style) {
        const rows = group;
        const line = L.polyline(
          rows.map((r) => r.slice(0, 2)),
          {
            color: "#245f85",
            bubblingMouseEvents: false,
            weight: path.star.magnitude <= 1.5 ? 5 : 3,
            dashArray:
              style === "day" ? "1 6" : style === "bright" ? "8 6" : null,
          },
        ).addTo(tracks);
        line.bindTooltip(
          `#${number} · ${utc(start[2]).slice(0, 10)} · ${path.star.identifiers[0]} · ${path.limit}`,
        );
        line.on("click", (e) => {
          const point = map.latLngToLayerPoint(e.latlng);
          let best = Infinity,
            row = rows[0];
          for (let i = 1; i < rows.length; i++) {
            const a = map.latLngToLayerPoint(rows[i - 1].slice(0, 2)),
              b = map.latLngToLayerPoint(rows[i].slice(0, 2));
            const delta = b.subtract(a),
              q = point.subtract(a);
            const f = Math.max(
              0,
              Math.min(
                1,
                (q.x * delta.x + q.y * delta.y) /
                  (delta.x ** 2 + delta.y ** 2 || 1),
              ),
            );
            const distance = point.distanceTo(a.add(delta.multiplyBy(f)));
            if (distance < best) {
              best = distance;
              row = interpolate(rows[i - 1], rows[i], f);
            }
          }
          choose(match, row);
        });
      }
      let previous;
      for (let i = 1; i < part.length; i++) {
        const style =
          part[i][4] > 0 ? "day" : part[i][5] > 0 ? "bright" : "dark";
        if (style !== previous) {
          if (group.length) stroke(previous);
          group = [part[i - 1]];
        }
        group.push(part[i]);
        previous = style;
      }
      if (group.length) stroke(previous);
    }
  });
  field("count").textContent =
    `${matches.length} of ${paths.length} regional stretches shown`;
}
document.querySelector(".controls").addEventListener("change", draw);
map.on("click", (e) => {
  origin = e.latlng;
  draw();
});
field("clear").onclick = () => {
  origin = null;
  draw();
};
field("csv").onclick = () => {
  const lines = [
    "track,part,utc,star,limit,mag,latitude_deg,longitude_deg,star_alt_deg,sun_alt_deg,limb,moon_lit_pct",
  ];
  for (const { number, path, parts } of matches)
    parts.forEach((part, i) => {
      for (const [lat, lon, t, alt, sun, limb, lit] of part)
        lines.push(
          [
            number,
            i + 1,
            utc(t),
            path.star.identifiers[0],
            path.limit,
            path.star.magnitude,
            lat,
            lon,
            alt,
            sun,
            limb < 0 ? "dark" : "bright",
            lit,
          ].join(","),
        );
    });
  save("graze-paths.csv", lines.join("\n") + "\n", "text/csv");
};
draw();
