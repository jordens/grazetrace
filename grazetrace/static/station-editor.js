/* global trackProject, projectChanged, highlightTerrainContact */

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
function warnAboutDraft(event) {
  event.preventDefault();
}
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
  if (form.inert) return;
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
        "Terrain height unavailable. Enter the aperture height in metres above WGS84 for station " +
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
    // Reports cover the whole array. Even selecting a station can extend the terrain crop.
    const changed = !selection || result.event.terrain !== next.terrain;
    if (changed) views.clear();
    pendingMove = false;
    window.removeEventListener("beforeunload", warnAboutDraft);
    displayView(result, fitArray);
    if (changed) projectChanged();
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
  const fullScan = report.querySelector('#chart-extent[aria-pressed="true"]');
  currentView = result;
  views.delete(result.active);
  views.set(result.active, result);
  if (views.size > 8) views.delete(views.keys().next().value);
  title.textContent = result.title;
  document.title = result.title + " · Grazetrace";
  note.textContent = result.note;
  navigation.innerHTML = result.navigation;
  report.innerHTML = result.figure;
  if (fullScan) report.querySelector("#chart-extent")?.click();
  showPrediction(result, fitArray);
  observeTerrain();
}
function setBusy(message = "") {
  if (message && placement) chooseMode(null);
  document.getElementById("map").inert = pendingMove;
  document.querySelector(".progress").textContent = message;
  form.inert = Boolean(message);
  for (const id of [
    "sites-table",
    "plan-exports",
    "project-actions",
    "track-tools",
  ])
    document.getElementById(id).inert = Boolean(message) || pendingMove;
  for (const button of form.querySelectorAll(
    "button[type=submit],button[type=reset]",
  ))
    button.hidden = !pendingMove;
  fieldSheet.disabled = lookup.disabled = pendingMove;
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
    const value = ["latitude", "longitude"].includes(input.name)
      ? site[input.name].toFixed(5)
      : String(site[input.name] ?? "");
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
  if (pendingMove && placement) chooseMode(null);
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
  showPrediction(currentView, false);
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

bindPlacementControls();
observeTerrain();
startStationView({
  select: (site) =>
    submitPlan({ ...plan(), active_station: site.name }, { selection: true }),
  move: (site, point) => moveStation(site, point.lat, point.lng),
  placeOnMap,
  displayStation,
  updateButtons(count, active) {
    addStation.disabled = count >= 64;
    removeStation.disabled = count <= 1;
    removeStation.textContent = "Remove station " + (active ?? "");
  },
});
