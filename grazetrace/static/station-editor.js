/* global projectStatus, highlightTerrainContact */

import {
  initial,
  startStationView,
  showPrediction,
  download,
  plan,
  placementPoint,
  highlightStation,
  showStationPosition,
} from "./station-map.js";

const editor = document.querySelector("#sites-table");
const editStatus = document.querySelector("#edit-status");
const addStation = document.querySelector("#add-station");
const removeStation = document.querySelector("#remove-station");
const place = document.querySelector("#place-array");
const size = document.querySelector("#replacement-size");
const report = document.querySelector("#report");
const navigation = document.querySelector("#sections");
const title = document.querySelector("header h1");
const note = document.querySelector("header p");
let currentView = {
  ...initial,
  title: title.textContent,
  note: note.textContent,
  navigation: navigation.innerHTML,
  figure: report.innerHTML,
};
const views = new Map([[initial.active, currentView]]);
let placement;
let pendingMove = false;
const terrainObserver = new IntersectionObserver((entries) => {
  for (const entry of entries)
    if (entry.isIntersecting && entry.target.isConnected)
      loadTerrain(entry.target);
});
function observeTerrain() {
  terrainObserver.disconnect();
  const button = document.querySelector("#load-terrain");
  if (button) {
    button.onclick = () => loadTerrain(button);
    terrainObserver.observe(button);
  }
}
async function fetchTerrain() {
  const response = await fetch(location.pathname + "?terrain-map", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(plan()),
  });
  if (!response.ok) throw new Error(await response.text());
  return response.text();
}
async function loadTerrain(button) {
  if (button.disabled) return;
  terrainObserver.unobserve(button);
  button.disabled = true;
  const status = button.nextElementSibling;
  const view = currentView;
  status.textContent = "Drawing lunar terrain…";
  try {
    view.terrain ??= fetchTerrain();
    const figure = await view.terrain;
    if (!button.isConnected) return;
    status.remove();
    button.outerHTML = figure;
    highlightTerrainContact();
  } catch (error) {
    delete view.terrain;
    status.textContent = "Could not draw lunar terrain. " + error.message;
    button.disabled = false;
  }
}
window.addEventListener("beforeunload", (event) => {
  if (pendingMove) event.preventDefault();
});
function chooseMode(button) {
  if (placement) placement.textContent = placement.dataset.idleLabel;
  placement = button;
  size.hidden = button !== place;
  const plotHint = document.querySelector("#plot-hint");
  if (plotHint) plotHint.hidden = button?.id !== "plot-move";
  const hint = document.querySelector("#placement-hint");
  hint.textContent = "";
  if (!button) return;
  button.dataset.idleLabel = button.textContent;
  if (button === place) {
    const count = plan().stations.length;
    hint.textContent = `Click the new array centre to replace ${count === 1 ? "the existing station" : `all ${count} stations`}.`;
    button.textContent = "Cancel array replacement";
  } else if (button === addStation) {
    hint.textContent = "Click the map at the new station position.";
    button.textContent = "Cancel station placement";
  } else {
    button.textContent = "Cancel station move";
  }
}
document.addEventListener("click", async (e) => {
  if (editor.inert || pendingMove) return;
  const toggle = e.target.closest("#plot-move");
  if (toggle) {
    chooseMode(placement === toggle ? null : toggle);
    return;
  }
  const panel = e.target.closest("#place-limb, #place-counts");
  if (!panel || placement?.id !== "plot-move") return;
  const project = plan();
  const station = project.stations.find(
    (site) => site.name === project.active_station,
  );
  if (!station) return;
  const target = placementPoint(panel, e);
  if (!target) return;
  const status = document.querySelector("#placement-action");
  chooseMode(null);
  await moveStation(station, target.lat, target.lng);
  if (status.isConnected && editStatus.textContent)
    status.textContent = editStatus.textContent;
});
async function submitPlan(
  next,
  { selection = false, fitArray = false, query = "" } = {},
) {
  if (editor.inert) return;
  editStatus.textContent = "";
  document.querySelector("#placement-hint").textContent = "";
  const name = next.active_station;
  if (selection && views.has(name)) {
    if (placement) chooseMode(null);
    displayView(views.get(name), false);
    return;
  }
  setBusy(name ? `Calculating station ${name}…` : "Calculating array…");
  highlightStation(name);
  report.setAttribute("aria-busy", "true");
  for (const button of report.querySelectorAll(".contact-time"))
    button.disabled = true;
  try {
    const response = await fetch(location.pathname + query, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(next),
    });
    if (!response.ok) throw new Error(await response.text());
    const result = await response.json();
    // Reports cover the whole array. Even selecting a station can extend the terrain crop.
    if (!selection || result.event.terrain !== next.terrain) views.clear();
    pendingMove = false;
    displayView(result, fitArray);
    editStatus.textContent = "";
    return result;
  } catch (error) {
    highlightStation();
    for (const button of report.querySelectorAll(".contact-time"))
      button.disabled = false;
    editStatus.textContent = "Could not update prediction. " + error.message;
  } finally {
    report.removeAttribute("aria-busy");
    setBusy();
  }
}
function displayView(result, fitArray) {
  currentView = result;
  views.delete(result.active);
  views.set(result.active, result);
  if (views.size > 8) views.delete(views.keys().next().value);
  projectStatus(true);
  title.textContent = result.title;
  document.title = result.title + " · Grazetrace";
  note.textContent = result.note;
  navigation.innerHTML = result.navigation;
  report.innerHTML = result.figure;
  showPrediction(result, fitArray);
  observeTerrain();
}
function setBusy(message = "") {
  if (message && placement) chooseMode(null);
  document.getElementById("map").inert = pendingMove;
  document.querySelector(".progress").textContent = message;
  for (const id of ["sites-table", "plan-exports", "track-tools"])
    document.getElementById(id).inert =
      Boolean(message) || (pendingMove && id !== "sites-table");
  const plotMove = document.querySelector("#plot-move");
  if (plotMove) plotMove.disabled = Boolean(message) || pendingMove;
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
  removeStation.onclick = removeActiveStation;
}

function placeOnMap({ lat, lng }) {
  const count = size.querySelector("input");
  if (
    (placement !== place && placement !== addStation) ||
    editor.inert ||
    (placement === place && !count.reportValidity())
  )
    return;
  const next = plan();
  const adding = placement === addStation;
  if (adding) {
    const names = new Set(next.stations.map((site) => site.name));
    let name;
    for (let i = 0; i < 64; i++) {
      const prefix = Math.floor(i / 26);
      name =
        (prefix ? String.fromCharCode(64 + prefix) : "") +
        String.fromCharCode(65 + (i % 26));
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
  submitPlan(next, { fitArray: !adding });
}

function removeActiveStation() {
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
  const updateFields = !pendingMove;
  showStationPosition(moved, updateFields, true);
  const result = await submitPlan({ ...next, active_station: site.name });
  if (!result) {
    showStationPosition(site, updateFields);
    if (updateFields)
      document.querySelector("#placement-hint").textContent =
        `Move failed. Station ${site.name} is back at its previous position.`;
  }
  return result;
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
    if (editing && placement) chooseMode(null);
    const plotMove = document.querySelector("#plot-move");
    if (plotMove) plotMove.disabled = editing;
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
    const coordinate = (input) =>
      input.value === input.defaultValue
        ? site[input.name]
        : input.valueAsNumber;
    const latitude = coordinate(form.elements.latitude);
    const longitude = coordinate(form.elements.longitude);
    if (latitude === site.latitude && longitude === site.longitude)
      form.reset();
    else moveStation(site, latitude, longitude);
  };
}
function instrumentCells(row, site, heightBasis) {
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
    submitPlan(next).then((updated) => {
      if (!updated) input.value = site.height;
    });
  };
  aperture.append(input, heightBasis);
  const lookup = document.createElement("button");
  lookup.textContent = "Use terrain + offset";
  lookup.title = "Set aperture to terrain height plus instrument offset";
  lookup.setAttribute(
    "aria-label",
    lookup.textContent + " for station " + site.name,
  );
  lookup.onclick = () =>
    submitPlan({ ...plan(), active_station: site.name }, { query: "?height" });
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
observeTerrain();
startStationView({
  select: (site) =>
    submitPlan({ ...plan(), active_station: site.name }, { selection: true }),
  move: (site, point) => moveStation(site, point.lat, point.lng),
  placeOnMap,
  coordinateCells,
  instrumentCells,
  updateButtons(count, active) {
    addStation.disabled = count >= 64;
    removeStation.disabled = count <= 1;
    removeStation.textContent = "Remove station " + (active ?? "");
  },
});
