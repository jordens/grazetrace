/* global trackProject, projectChanged, highlightTerrainContact */

import {
  initial,
  allowStationDrag,
  startStationView,
  showPrediction,
  download,
  highlightStation,
  showStationPosition,
} from "./station-map.js";

const editor = document.querySelector("#sites-table");
const editStatus = document.querySelector("#edit-status");
const addStation = document.querySelector("#add-station");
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
function plan() {
  const { prediction, ...inputs } = currentView.event;
  return structuredClone(inputs);
}

const views = new Map([[initial.active, currentView]]);
trackProject(() => {
  const {
    stations,
    array_reference,
    terrain,
    timeline_epoch,
    elevation_sources,
  } = currentView.event;
  return [
    array_reference?.latitude,
    array_reference?.longitude,
    array_reference?.height,
    terrain,
    timeline_epoch,
    stations.map((site) => [
      site.name,
      site.latitude,
      site.longitude,
      site.height,
      elevation_sources?.[site.height_source] ?? site.height_source,
    ]),
  ];
});
let placing = false;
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
function warnAboutDraft(event) {
  event.preventDefault();
}
function setPlacement(enabled) {
  placing = enabled;
  addStation.setAttribute("aria-pressed", String(enabled));
  document.getElementById("map").classList.toggle("placing", enabled);
  document.getElementById("placement-hint").textContent = enabled
    ? "Click map to place station."
    : "";
}
async function submitPlan(next, { selection = false, query = "" } = {}) {
  if (form.inert) return;
  editStatus.textContent = "";
  const name = next.active_station;
  if (selection && views.has(name)) {
    if (placing) setPlacement(false);
    displayView(views.get(name));
    return;
  }
  setBusy(name ? `Calculating station ${name}…` : "Calculating array…");
  highlightStation(name);
  report.setAttribute("aria-busy", "true");
  for (const button of report.querySelectorAll(".contact-time"))
    button.disabled = true;
  try {
    const send = () =>
      fetch(location.pathname + query, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(next),
      });
    let response = await send();
    const placed = next.stations?.find(
      (site) => site.name === name && site.height == null,
    );
    if (response.status === 422 && placed) {
      const input = window.prompt(
        "Terrain height unavailable. Enter the aperture height in metres above the WGS84 ellipsoid for station " +
          name +
          ".",
      );
      if (input?.trim() && Number.isFinite(Number(input))) {
        Object.assign(placed, {
          height: Number(input),
          height_source: "manual",
        });
        response = await send();
      }
    }
    if (!response.ok) throw new Error(await response.text());
    const result = await response.json();
    if (!selection) views.clear();
    pendingMove = false;
    window.removeEventListener("beforeunload", warnAboutDraft);
    displayView(result);
    if (!selection) projectChanged();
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
function displayView(result) {
  currentView = result;
  views.delete(result.active);
  views.set(result.active, result);
  if (views.size > 8) views.delete(views.keys().next().value);
  title.textContent = result.title;
  document.title = result.title + " · Grazetrace";
  note.textContent = result.note;
  navigation.innerHTML = result.navigation;
  report.innerHTML = result.figure;
  showPrediction(result);
  observeTerrain();
}
function setBusy(message = "") {
  if (message && placing) setPlacement(false);
  allowStationDrag(!message && !pendingMove);
  addStation.disabled =
    Boolean(message) || pendingMove || currentView.stations.length >= 64;
  document.querySelector(".progress").textContent = message;
  form.inert = Boolean(message);
  for (const id of ["sites-table", "plan-exports", "project-actions"])
    document.getElementById(id).inert = Boolean(message) || pendingMove;
  for (const button of form.querySelectorAll(
    "button[type=submit],button[type=reset]",
  ))
    button.hidden = !pendingMove;
  fieldSheet.disabled = lookup.disabled = pendingMove;
}
async function downloadFieldSheet(site) {
  setBusy("Preparing field sheet for station " + site.name + "…");
  try {
    const response = await fetch(location.pathname + "?field", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...currentView.event, active_station: site.name }),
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

document.addEventListener("submit", (event) => {
  if (event.target.matches("#rescout, #update-star"))
    event.target.elements.plan.value = JSON.stringify(plan());
  if (event.target.id === "rescout")
    document.querySelector(".progress").textContent =
      "Calculating the scouting track…";
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) document.querySelector(".progress").textContent = "";
});
addStation.onclick = () => setPlacement(!placing);
document.addEventListener("keydown", (event) => {
  if (placing && event.key === "Escape") setPlacement(false);
});

function placeOnMap({ lat, lng }) {
  if (!placing || editor.inert) return;
  setPlacement(false);
  const next = plan();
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
  submitPlan(next);
}

function removeStation(active) {
  const next = plan();
  if (!window.confirm("Remove station " + active + " from this project?"))
    return;
  const index = next.stations.findIndex((site) => site.name === active);
  next.stations.splice(index, 1);
  next.station_count = next.stations.length;
  next.active_station =
    next.stations[Math.min(index, next.stations.length - 1)].name;
  submitPlan(next);
}

async function moveStation(site, latitude, longitude, height = site.height) {
  const positionChanged =
    latitude !== site.latitude || longitude !== site.longitude;
  if (!positionChanged && height === site.height) return;
  const next = plan();
  const moved = next.stations.find((s) => s.name === site.name);
  Object.assign(moved, editedAperture(moved, latitude, longitude, height));
  showStationPosition(moved, positionChanged);
  if (
    positionChanged &&
    height === site.height &&
    site.height_source !== "manual"
  ) {
    delete moved.height;
    delete moved.height_source;
  }
  const result = await submitPlan({ ...next, active_station: site.name });
  if (!result && !pendingMove) {
    displayStation(site);
    document.getElementById("station-heading").textContent =
      "Station " + site.name;
    highlightStation(site.name);
    for (const input of fields) input.value = moved[input.name] ?? height;
    const error = editStatus.textContent;
    draftChanged();
    editStatus.textContent = error + " Apply to retry or cancel the edit.";
  }
  return result;
}

function editedAperture(site, latitude, longitude, height) {
  const moved = latitude !== site.latitude || longitude !== site.longitude;
  const sample = site.mapped_surface;
  const estimated =
    sample && [sample.dataset, sample.source].includes(site.height_source);
  return {
    ...site,
    latitude,
    longitude,
    height,
    height_source:
      height !== site.height || (moved && estimated)
        ? "manual"
        : site.height_source,
    mapped_surface: moved ? undefined : sample,
    offset: moved ? undefined : site.offset,
  };
}

const form = document.querySelector("#station-edit");
const fields = [...form.querySelectorAll("input")];
const fieldSheet = document.querySelector("#field-sheet");
const lookup = document.querySelector("#lookup-height");
let selectedSite;
function displayStation(site) {
  selectedSite = site;
  for (const input of fields) {
    const value =
      site[input.name]?.toFixed(input.name === "height" ? 2 : 5) ?? "";
    input.defaultValue = input.value = value;
  }
  fieldSheet.textContent = "Download field sheet for station " + site.name;
}
function draftValue(input) {
  // An untouched coordinate keeps its full precision behind the rounded display.
  return input.defaultValue !== "" &&
    input.valueAsNumber === Number(input.defaultValue)
    ? selectedSite[input.name]
    : input.valueAsNumber;
}
function draftChanged() {
  pendingMove = fields.some(
    (input) => draftValue(input) !== selectedSite[input.name],
  );
  if (pendingMove) window.addEventListener("beforeunload", warnAboutDraft);
  else window.removeEventListener("beforeunload", warnAboutDraft);
  if (pendingMove && placing) setPlacement(false);
  if (fields.every((input) => input.validity.valid)) {
    const { latitude, longitude, height } = form.elements;
    showStationPosition(
      editedAperture(
        selectedSite,
        draftValue(latitude),
        draftValue(longitude),
        draftValue(height),
      ),
    );
  }
  setBusy();
  editStatus.textContent = pendingMove
    ? "Station inputs edited. Results show the last calculation."
    : "";
}
form.oninput = draftChanged;
form.onreset = () => {
  showPrediction(currentView);
  draftChanged();
};
form.onsubmit = (event) => {
  event.preventDefault();
  if (!pendingMove) return;
  const { latitude, longitude, height } = form.elements;
  moveStation(
    selectedSite,
    draftValue(latitude),
    draftValue(longitude),
    draftValue(height),
  );
};
lookup.onclick = () =>
  submitPlan(
    { ...plan(), active_station: selectedSite.name },
    { query: "?height" },
  );
fieldSheet.onclick = () => downloadFieldSheet(selectedSite);

observeTerrain();
startStationView({
  select: (site) =>
    submitPlan(
      { ...currentView.event, active_station: site.name },
      { selection: true, query: "?station" },
    ),
  move: (site, point) => moveStation(site, point.lat, point.lng),
  placeOnMap,
  displayStation,
  remove: removeStation,
});
setBusy();
