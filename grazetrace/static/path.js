/* global targetLookup, L, streetLayer, nearestLongitude, candidateStretch, lookupStar, discoveryView */

const {
  rows,
  paths,
  omitted,
  filename,
  sha256,
  edition,
  altitude,
  solutions,
  target: singleTarget,
} = JSON.parse(document.querySelector("#data").textContent);
let target = singleTarget,
  position,
  selectedPath;
document.querySelector("h1").textContent = paths
  ? "Browse annual grazes"
  : "Published path · " + target;
const row = document.querySelector("#row"),
  catalogue = document.querySelector("#catalogue");
const statusOutput = document.querySelector("output");
const map = L.map("map");
streetLayer(19).addTo(map);
for (const [label, star] of Object.entries(solutions))
  catalogue.add(new Option(label, JSON.stringify(star)));
catalogue.add(new Option("Look up a catalogue designation…", "lookup"));
function selectKnown(identifiers) {
  const matches = Object.values(solutions).filter((star) =>
    star.identifiers?.some((id) => identifiers.includes(id)),
  );
  const designation =
    identifiers.find((id) => /^SAO \d+$/.test(id)) ??
    identifiers.find((id) => /^(?:ZC|XZ) \d+$/.test(id));
  catalogue.value = matches.length === 1 ? JSON.stringify(matches[0]) : "";
  if (!matches.length && designation) catalogue.value = "lookup";
  document.querySelector("#gaia").value = designation ?? "";
  document.querySelector("#gaia-choice").hidden = catalogue.value !== "lookup";
}
if (!paths) {
  selectKnown([target]);
  document.querySelector("#target").textContent = target;
  targetLookup(target);
  const points = [];
  for (const [lat, lon, utc] of rows) {
    const previous = points.at(-1)?.lng ?? lon;
    points.push(L.latLng(lat, nearestLongitude(lon, previous)));
    row.add(
      new Option(
        utc.slice(0, 10) +
          " " +
          utc.slice(11, 19) +
          " UTC · " +
          lat.toFixed(4) +
          "°, " +
          lon.toFixed(4) +
          "°",
      ),
    );
  }
  map.fitBounds(L.polyline(points).addTo(map).getBounds(), {
    padding: [16, 16],
    maxZoom: 12,
  });
  const marker = L.circleMarker(points[0], {
    radius: 5,
    color: "#963c16",
  }).addTo(map);
  position = rows[0];
  document.querySelector("#position").textContent =
    "Published altitude " + altitude + " m above mean sea level.";
  row.onchange = () => {
    position = rows[row.selectedIndex];
    marker.setLatLng(points[row.selectedIndex]);
    map.panTo(marker.getLatLng());
  };
  map.on("click", (e) => {
    const distances = points.map((p) => map.distance(p, e.latlng));
    row.selectedIndex = distances.indexOf(Math.min(...distances));
    row.onchange();
  });
} else {
  const field = (id) => document.getElementById(id);
  const select = field("events"),
    form = document.querySelector("form");
  field("row-choice").hidden = true;
  field("filters").hidden = field("event-choice").hidden = false;
  const outlines = L.layerGroup().addTo(map),
    selection = L.layerGroup().addTo(map);
  // Use one continuous longitude range for drawing and interpolating each track.
  const firstLongitude = paths[0].rows[0][1];
  for (const path of paths) {
    let previous = firstLongitude;
    for (const row of path.rows) {
      row[1] = nearestLongitude(row[1], previous);
      previous = row[1];
    }
  }
  let matches;
  function draw(parts, layer, style) {
    for (const part of parts) {
      if (part.length === 1)
        L.circleMarker(part[0], { ...style, radius: 2 }).addTo(layer);
      else L.polyline(part, style).addTo(layer);
    }
  }
  const bounds = L.latLngBounds(
    paths.flatMap((p) => p.rows.map((r) => r.slice(0, 2))),
  );
  const viewState = discoveryView(map, bounds, {
    key: "annual:" + sha256,
    filters: ["mag", "lit", "moon", "sun"],
    reset() {
      preferred = null;
      selectedPath = null;
      search();
    },
  });
  let preferred = viewState.event;
  function choose() {
    selection.clearLayers();
    const match = matches[select.selectedIndex];
    form.hidden = !match;
    if (!match) return;
    const { path, stretch } = match;
    if (selectedPath !== path) {
      selectKnown(path.companion_note ? [] : path.identifiers);
      field("solution").value = "";
    }
    selectedPath = path;
    target = path.target;
    position = stretch.position;
    field("target").textContent = target;
    targetLookup(
      path.identifiers.find((id) => id.startsWith("SAO ")) ??
        target.split(" · ")[0],
    );
    field("companion").textContent = path.companion_note ?? "";
    draw(stretch.parts, selection, { color: "#963c16", weight: 3 });
    L.circleMarker(position.slice(0, 2), { radius: 5, color: "#963c16" }).addTo(
      selection,
    );
    field("position").textContent =
      position[2].slice(0, 19).replace("T", " ") +
      " UTC · " +
      position[0].toFixed(3) +
      "°, " +
      L.latLng(position[0], position[1]).wrap().lng.toFixed(3) +
      "° · Moon " +
      stretch.moon.toFixed(1) +
      "°, Sun " +
      stretch.sun.toFixed(1) +
      "°";
  }
  function search() {
    const cuts = {};
    for (const [id, fallback] of Object.entries({
      mag: Infinity,
      lit: 100,
      moon: -90,
      sun: 90,
    })) {
      if (!field(id).reportValidity()) {
        form.hidden = true;
        return;
      }
      cuts[id] = field(id).value === "" ? fallback : field(id).valueAsNumber;
    }
    matches = [];
    outlines.clearLayers();
    select.replaceChildren();
    const view = map.getBounds();
    const ranges = [
      [view.getSouth(), view.getNorth()],
      [view.getWest(), view.getEast()],
      null,
      [cuts.moon, Infinity],
      [-Infinity, cuts.sun],
    ];
    for (const path of paths) {
      const stretch = candidateStretch(path, map.getCenter(), cuts, ranges);
      if (!stretch) continue;
      matches.push({ path, stretch });
      draw(stretch.parts, outlines, {
        color: "#427080",
        weight: 1.5,
        interactive: false,
      });
      select.add(
        new Option(
          [
            path.date,
            path.target,
            path.limit + " limit",
            path.magnitude + " mag",
            path.lit === null ? "" : path.lit + "% lit",
            path.eclipse ? "eclipse" : "",
          ]
            .filter(Boolean)
            .join(" · "),
        ),
      );
    }
    field("coverage").textContent =
      edition +
      " · " +
      matches.length +
      " of " +
      paths.length +
      " published stellar paths in view · " +
      filename +
      (omitted.length ? " · Omitted: " + omitted.join(", ") : "");
    const previous = matches.findIndex((match) =>
      preferred !== null
        ? String(match.path.number) === preferred
        : match.path === selectedPath,
    );
    if (previous >= 0) select.selectedIndex = previous;
    choose();
  }
  select.onchange = () => {
    choose();
    preferred = String(selectedPath.number);
    viewState.rememberEvent(preferred);
  };
  field("filters").onchange = search;
  map.on("moveend resize", search);
  search();
}
function addSolution({ title, star }) {
  if (!star || !Number.isFinite(star.ra_deg) || !Number.isFinite(star.dec_deg))
    throw new Error("Choose an event JSON containing a catalogue solution.");
  catalogue.add(
    new Option(
      title + " · " + (star.source ?? "catalogue position"),
      JSON.stringify(star),
    ),
  );
}
catalogue.onchange = () => {
  document.querySelector("#gaia-choice").hidden = catalogue.value !== "lookup";
};
document.querySelector("#solution").onchange = async (e) => {
  catalogue.value = "";
  try {
    const doc = JSON.parse(await e.target.files[0].text());
    addSolution(doc.inputs?.event ?? doc);
    catalogue.selectedIndex = catalogue.length - 1;
    catalogue.onchange();
    statusOutput.textContent = "";
  } catch {
    statusOutput.textContent =
      "Choose an event JSON containing the target’s catalogue solution.";
  }
};
document.querySelector("form").onsubmit = async (e) => {
  e.preventDefault();
  const form = e.target;
  if (!catalogue.value) {
    statusOutput.textContent =
      "Select the catalogue solution for " + target + ".";
    return;
  }
  const [latitude, longitude, epoch] = position;
  const label = selectedPath
    ? target + " · " + selectedPath.limit + " limit"
    : target;
  const published = { filename, sha256, target, nominal_msl_m: altitude };
  if (selectedPath) {
    published.edition = edition;
    published.number = selectedPath.number;
    if (selectedPath.companion_note)
      published.companion_note = selectedPath.companion_note;
    published.limit = selectedPath.limit;
    published.magnitude = selectedPath.magnitude;
    published.date = selectedPath.date;
  }
  form.inert = true;
  try {
    statusOutput.textContent = "Reading catalogue solution…";
    const star =
      catalogue.value === "lookup"
        ? await lookupStar(document.querySelector("#gaia").value)
        : JSON.parse(catalogue.value);
    form.elements.plan.value = JSON.stringify({
      title: label + " · " + epoch.slice(0, 10),
      epoch,
      reference: {
        latitude,
        longitude: L.latLng(latitude, longitude).wrap().lng,
        height: document.querySelector("#height").valueAsNumber,
      },
      star,
      published_path: published,
    });
    statusOutput.textContent = "Preparing the scouting map…";
    form.submit();
  } catch (error) {
    form.inert = false;
    statusOutput.textContent = error.message;
  }
};
window.addEventListener("pageshow", () => {
  const form = document.querySelector("form");
  if (form.inert) statusOutput.textContent = "";
  form.inert = false;
});
