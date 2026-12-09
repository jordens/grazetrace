import {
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
} from "./station-map.js";
const editor = document.querySelector("#sites-table");
const editStatus = document.querySelector("#edit-status");
const addStation = document.querySelector("#add-station");
const removeStation = document.querySelector("#remove-station");
const place = document.querySelector("#place-array");
const size = document.querySelector("#replacement-size");
let placement;
let pendingMove;
window.addEventListener("beforeunload", (event) => {
  if (pendingMove) event.preventDefault();
});
function chooseMode(button) {
  placement = button;
  size.hidden = button !== place;
  place.textContent =
    button === place ? "Cancel array placement" : "Place array on map";
  addStation.textContent =
    button === addStation ? "Cancel station placement" : "Add station on map";
  editStatus.textContent =
    button === place
      ? "Click near the track to place a new line of stations across it."
      : button === addStation
        ? "Click the map at the new station position."
        : "";
}
document.addEventListener("click", async (e) => {
  const panel = e.target.closest("#place-limb, #place-counts");
  if (!panel || !guide?.click || editor.inert || pendingMove) return;
  const project = plan();
  const station = project.stations.find(
    (site) => site.name === project.active_station,
  );
  if (!station) return;
  const box = panel.getBoundingClientRect();
  const x = (e.clientX - box.left) / box.width,
    y = 1 - (e.clientY - box.top) / box.height;
  const { height_km, zero_m, ground_m_per_km } = guide.click;
  const height = height_km[0] + y * (height_km[1] - height_km[0]);
  const fractionAcrossScan =
    panel.id === "place-counts" ? guide.click.count_fraction : x;
  const index =
    Math.max(0, Math.min(1, fractionAcrossScan)) * (ground_m_per_km.length - 1);
  const first = Math.floor(index);
  const scale =
    ground_m_per_km[first] +
    (index - first) *
      (ground_m_per_km[Math.ceil(index)] - ground_m_per_km[first]);
  const offset = zero_m + height * scale;
  if (Math.abs(offset - zero_m) < 0.01) return;
  const { offsets, points } = guide;
  const hiIndex = offsets.findIndex((v) => v >= offset);
  if (hiIndex < 0 || offset < offsets[0]) return;
  const loIndex = Math.max(0, hiIndex - 1);
  const fraction =
    hiIndex === loIndex
      ? 0
      : (offset - offsets[loIndex]) / (offsets[hiIndex] - offsets[loIndex]);
  const a = localPoint(...points[loIndex]),
    b = localPoint(...points[hiIndex]);
  const target = L.latLng(a.map((v, i) => v + fraction * (b[i] - v))).wrap();
  const status = document.querySelector("#placement-action");
  await moveStation(station, target.lat, target.lng);
  if (status.isConnected && editStatus.textContent)
    status.textContent = editStatus.textContent;
});
async function submitPlan(next, keepView = true, query = "") {
  if (editor.inert) return;
  setBusy("Calculating…");
  try {
    const response = await fetch(location.pathname + query, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(next),
    });
    if (!response.ok) throw new Error(await response.text());
    const result = await response.json();
    projectStatus(true);
    document.querySelector("header h1").textContent = result.title;
    document.title = result.title + " · Grazetrace";
    document.querySelector("header p").textContent = result.note;
    document.querySelector("#sections").innerHTML = result.navigation;
    document.querySelector("#report").innerHTML = result.figure;
    showPrediction(result, !keepView);
    editStatus.textContent = "";
    return result;
  } catch (error) {
    editStatus.textContent = "Could not update prediction. " + error.message;
  } finally {
    setBusy();
    drawStations();
  }
}
function setBusy(message = "") {
  if (message && placement) chooseMode(null);
  if (message) stationPins.eachLayer((pin) => pin.dragging.disable());
  document.querySelector(".progress").textContent = message;
  for (const id of ["sites-table", "plan-exports", "track-tools"])
    document.getElementById(id).inert = Boolean(message);
}
async function downloadFieldSheet(site) {
  setBusy("Preparing field sheet for station " + site.name + "…");
  try {
    const response = await fetch(location.pathname + "?field", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...plan(), active_station: site.name }),
    });
    if (!response.ok) throw new Error(await response.text());
    download(await response.blob(), "field-sheet.html", site);
    editStatus.textContent = response.headers.get("X-Grazetrace-Offline-Roads")
      ? "Field sheet downloaded without offline roads."
      : "Field sheet ready.";
  } catch (error) {
    editStatus.textContent = "Could not export. " + error.message;
  } finally {
    setBusy();
    drawStations();
  }
}

function bindPlacementControls() {
  for (const id of ["rescout", "update-star"]) {
    const form = document.getElementById(id);
    form.onsubmit = () => {
      form.elements.plan.value = JSON.stringify(plan());
    };
  }
  const count = size.querySelector("input");
  place.onclick = () => {
    count.value = plan().stations.length;
    chooseMode(placement === place ? null : place);
  };
  addStation.onclick = () =>
    chooseMode(placement === addStation ? null : addStation);
  map.on("click", (event) => {
    if (
      !placement ||
      editor.inert ||
      (placement === place && !count.reportValidity())
    )
      return;
    const { lat, lng } = event.latlng.wrap();
    const next = plan();
    const adding = placement === addStation;
    if (adding) {
      const names = new Set(next.stations.map((site) => site.name));
      let name;
      for (let i = 0; i < 64; i++) {
        name = i < 26 ? String.fromCharCode(65 + i) : String(i + 1);
        if (!names.has(name)) break;
      }
      next.stations.push({ name, latitude: lat, longitude: lng });
      next.active_station = name;
      next.station_count = next.stations.length;
    } else {
      next.station_count = count.valueAsNumber;
      delete next.stations;
      delete next.active_station;
      delete next.timeline_epoch;
      next.array_reference = {
        latitude: lat,
        longitude: lng,
        height: next.reference.height,
      };
    }
    submitPlan(next, adding);
  });
  removeStation.onclick = () => {
    const next = plan();
    const active = next.active_station;
    if (!window.confirm("Remove station " + active + " from this project?"))
      return;
    const index = next.stations.findIndex((site) => site.name === active);
    next.stations.splice(index, 1);
    next.station_count = next.stations.length;
    next.active_station =
      next.stations[Math.min(index, next.stations.length - 1)].name;
    submitPlan(next);
  };
}

async function moveStation(site, latitude, longitude) {
  if (latitude === site.latitude && longitude === site.longitude) return;
  const next = plan();
  const moved = next.stations.find((s) => s.name === site.name);
  Object.assign(moved, { latitude, longitude });
  // Keep the aperture's original credit when dropping the old terrain sample.
  moved.height_source =
    next.elevation_sources?.[moved.height_source] ?? moved.height_source;
  delete moved.mapped_surface;
  const updated = await submitPlan({ ...next, active_station: site.name });
  if (updated)
    map.panInside(localPoint(latitude, longitude), {
      padding: [20, 20],
      animate: false,
    });
}
function coordinateCells(row, site) {
  const form = document.createElement("form");
  form.id = "position-" + row.sectionRowIndex;
  const move = document.createElement("button");
  move.textContent = "Move";
  move.hidden = true;
  const cancel = document.createElement("button");
  cancel.type = "reset";
  cancel.textContent = "Cancel";
  cancel.hidden = true;
  function editingPosition(editing) {
    pendingMove = editing;
    move.hidden = cancel.hidden = !editing;
    for (const id of ["map", "track-tools", "plan-exports"])
      document.getElementById(id).inert = editing;
    for (const cell of editor.querySelectorAll("tbody td")) {
      cell.inert =
        editing && ![...form.elements].some((el) => cell.contains(el));
    }
    editStatus.textContent = editing
      ? "Move or cancel station " + site.name + " before saving."
      : "";
  }
  form.onreset = () => editingPosition(false);
  for (const [name, limit] of [
    ["latitude", 90],
    ["longitude", 180],
  ]) {
    const cell = row.insertCell();
    const value = site[name].toFixed(5);
    const input = document.createElement("input");
    input.type = "number";
    input.name = name;
    input.required = true;
    input.step = "any";
    input.min = -limit;
    input.max = limit;
    input.defaultValue = value;
    input.setAttribute(
      "aria-label",
      name + " in degrees for station " + site.name,
    );
    input.setAttribute("form", form.id);
    input.oninput = () => {
      editingPosition(
        [...form.elements].some(
          (el) =>
            el.type === "number" &&
            (el.validity.badInput || el.value !== el.defaultValue),
        ),
      );
    };
    cell.append(input);
    if (name === "longitude") cell.append(form);
  }
  form.append(move, cancel);
  form.onsubmit = (e) => {
    e.preventDefault();
    editingPosition(false);
    const coordinate = (input) =>
      input.value === input.defaultValue
        ? site[input.name]
        : input.valueAsNumber;
    moveStation(
      site,
      coordinate(form.elements.latitude),
      coordinate(form.elements.longitude),
    );
  };
}
function fillCells(row, site) {
  coordinateCells(row, site);
  const surface = row.insertCell();
  showTerrainHeight(surface, site.mapped_surface);
  const aperture = row.insertCell();
  const input = document.createElement("input");
  input.type = "number";
  input.step = "any";
  input.required = true;
  input.value = site.height;
  input.setAttribute(
    "aria-label",
    "Aperture height in metres for station " + site.name,
  );
  input.onkeydown = (e) => {
    if (e.key === "Enter") input.blur();
  };
  input.onchange = () => {
    if (!input.reportValidity()) {
      input.value = site.height;
      return;
    }
    if (input.valueAsNumber === site.height) return;
    const next = plan();
    Object.assign(
      next.stations.find((s) => s.name === site.name),
      { height: input.valueAsNumber, height_source: "manual" },
    );
    submitPlan(next);
  };
  aperture.append(input, apertureBasis(site));
  const lookup = document.createElement("button");
  lookup.textContent = "Look up";
  lookup.title = "Set aperture to terrain height plus instrument offset";
  lookup.setAttribute("aria-label", lookup.title + " for station " + site.name);
  lookup.onclick = () =>
    submitPlan({ ...plan(), active_station: site.name }, true, "?height");
  aperture.append(" ", lookup);
  const sheet = document.createElement("button");
  sheet.textContent = "Download";
  sheet.setAttribute(
    "aria-label",
    "Download field sheet for station " + site.name,
  );
  sheet.onclick = () => downloadFieldSheet(site);
  const cell = row.insertCell();
  cell.className = "screen-only";
  cell.append(sheet);
}

bindPlacementControls();
startStationView({
  select: (site) => submitPlan({ ...plan(), active_station: site.name }),
  move: (site, point) => moveStation(site, point.lat, point.lng),
  fillCells,
  updateButtons(count, active) {
    addStation.disabled = count >= 64;
    removeStation.disabled = count <= 1;
    removeStation.textContent = "Remove station " + (active ?? "");
  },
});
