/* global L, nearestLongitude */
/* exported discoveryView */

// Calendar bookmarks describe the whole view. On a plain visit magnitude
// starts at the page default. Annual tables resume only against their own hash.
function discoveryView(map, bounds, { key, filters, edition, reset }) {
  const controls = filters.map((id) => document.getElementById(id));
  const defaults = controls.map((control) => control.value);
  const storageKey = "grazetrace:view:" + key;
  const fragment = new URLSearchParams(location.hash.slice(1));
  const linked = edition && fragment.has("view");
  let state = linked ? fragment : new URLSearchParams();
  if (!linked) {
    try {
      state = new URLSearchParams(localStorage.getItem(storageKey) || "");
    } catch {
      // Storage may be unavailable in standalone files.
    }
  }
  for (const [i, control] of controls.entries()) {
    if (
      !state.has(control.id) ||
      (edition &&
        !linked &&
        (control.id === "mag" ||
          (control.id === "month" && state.get("edition") !== edition)))
    )
      continue;
    const value = state.get(control.id);
    control.value = value;
    if (control.value !== value || !control.validity.valid)
      control.value = defaults[i];
  }
  const view = (state.get("view") || "").split(",").map(Number);
  if (
    view.length === 3 &&
    view.every(Number.isFinite) &&
    Math.abs(view[0]) <= 85.1 &&
    Math.abs(view[1]) <= 540 &&
    Number.isInteger(view[2]) &&
    view[2] >= 0 &&
    view[2] <= map.getMaxZoom()
  )
    map.setView(view.slice(0, 2), view[2]);
  else map.fitBounds(bounds);

  function snapshot() {
    const center = map.getCenter(),
      zoom = map.getZoom();
    const precision = Math.max(
      2,
      Math.ceil(Math.log10((256 * 2 ** zoom) / 360)),
    );
    const result = new URLSearchParams({
      view: [
        center.lat.toFixed(precision),
        center.lng.toFixed(precision),
        zoom,
      ].join(","),
    });
    for (const control of controls) result.set(control.id, control.value);
    return result;
  }
  function bookmark(params) {
    if (!edition) return;
    const url = new URL(location.href);
    url.hash = params.toString();
    try {
      history.replaceState(history.state, "", url);
    } catch {
      // File viewers may restrict history updates.
    }
  }
  function save() {
    if (controls.some((control) => !control.validity.valid)) return;
    const params = snapshot();
    if (state.has("event")) params.set("event", state.get("event"));
    bookmark(params);
    if (edition) params.set("edition", edition);
    try {
      localStorage.setItem(storageKey, params.toString());
    } catch {
      // Viewing and bookmarking still work without persistent storage.
    }
  }
  if (!linked && state.has("view")) bookmark(snapshot());
  if (edition) window.addEventListener("hashchange", () => location.reload());
  for (const control of controls) control.addEventListener("input", save);
  map.on("moveend", save);
  const clearLocation = locateOnMap(map, bounds);
  document.getElementById("reset-view").onclick = () => {
    clearLocation();
    controls.forEach((control, i) => {
      control.value = defaults[i];
    });
    state.delete("event");
    map.fitBounds(bounds, { animate: false });
    reset();
    bookmark(new URLSearchParams());
    try {
      localStorage.removeItem(storageKey);
    } catch {
      // Storage is optional.
    }
  };
  return {
    event: state.get("event"),
    rememberEvent(number) {
      state.set("event", String(number));
      save();
    },
  };
}

function locateOnMap(map, bounds) {
  const button = document.getElementById("locate");
  const status = document.getElementById("location-status");
  const fix = L.layerGroup().addTo(map);
  let request = 0;
  button.hidden = !navigator.geolocation;
  function clear() {
    request++;
    fix.clearLayers();
    button.disabled = false;
    status.textContent = "";
  }
  button.onclick = () => {
    clear();
    const current = request;
    button.disabled = true;
    status.textContent = "Locating…";
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        if (current !== request) return;
        button.disabled = false;
        const location = L.latLng(
          coords.latitude,
          nearestLongitude(coords.longitude, bounds.getCenter().lng),
        );
        if (!bounds.contains(location)) {
          status.textContent = "Your location is outside this map’s coverage.";
          return;
        }
        const circle = L.circle(location, {
          radius: coords.accuracy,
          interactive: false,
        }).addTo(fix);
        L.circleMarker(location, {
          radius: 4,
          fillOpacity: 1,
          interactive: false,
        }).addTo(fix);
        map.fitBounds(circle.getBounds(), {
          maxZoom: 9,
          padding: [24, 24],
          animate: false,
        });
        status.textContent =
          "Location accuracy: " + Math.ceil(coords.accuracy) + " m";
      },
      (error) => {
        if (current !== request) return;
        button.disabled = false;
        status.textContent =
          error.code === 1
            ? "Location permission denied."
            : error.code === 3
              ? "Location request timed out."
              : "Location unavailable.";
      },
      { timeout: 10000 },
    );
  };
  return clear;
}
