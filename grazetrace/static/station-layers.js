/* global L, streetLayer, aerialLayer */
/* exported addStationLayers */

function addStationLayers(map, { roads, landmarks, missing_landmarks, event }) {
  const offline = L.layerGroup();
  map.createPane("offlineMap").style.zIndex = 350;
  const renderer = L.canvas({ pane: "offlineMap" });
  const styles = {
    land_use: ["Fields", "#e7ddb7", "#cfc39a"],
    land: ["Woodland", "#a9c99a", "#7d9e71"],
    water: ["Water", "#9dcbdf", "#508fae"],
    building: ["Buildings", "#cbb4ab", "#92796f"],
  };
  const key = document.querySelector("#offline-key");
  const hasLandmarks = Object.keys(landmarks).length > 0;
  for (const [kind, collection] of Object.entries(landmarks)) {
    const [label, fill, stroke] = styles[kind];
    L.geoJSON(collection, {
      pane: "offlineMap",
      renderer,
      style: {
        color: stroke,
        weight: kind === "water" ? 1.5 : 0.8,
        opacity: 1,
        fillColor: fill,
        fillOpacity: 0.9,
      },
      onEachFeature(feature, layer) {
        const { name, class: detail } = feature.properties;
        const text = document.createElement("span");
        text.textContent = [
          name,
          detail?.replaceAll("_", " ") ||
            (kind === "building" ? "Building" : label),
        ]
          .filter(Boolean)
          .join(" · ");
        layer.bindTooltip(text);
      },
    }).addTo(offline);
    const item = document.createElement("span");
    const swatch = document.createElement("i");
    swatch.style.backgroundColor = fill;
    swatch.style.borderColor = stroke;
    item.append(swatch, label);
    key.append(item);
  }
  offline.on("add remove", (e) => {
    key.hidden = e.type === "remove" || !hasLandmarks;
  });
  if (roads) {
    L.geoJSON(roads, {
      pane: "offlineMap",
      renderer,
      style(feature) {
        const { subtype, class: kind } = feature.properties;
        if (subtype === "rail")
          return { color: "#636573", weight: 2, dashArray: "8 3 2 3" };
        if (subtype === "water")
          return { color: "#4982a1", weight: 2, dashArray: "6 4" };
        if (kind === "track")
          return { color: "#897252", weight: 2, dashArray: "5 3" };
        if (
          ["path", "footway", "cycleway", "bridleway", "steps"].includes(kind)
        )
          return { color: "#796e59", weight: 1.6, dashArray: "2 3" };
        return { color: "#a78f70", weight: 2.5 };
      },
      onEachFeature(feature, layer) {
        const { name, subtype, class: kind } = feature.properties;
        const description =
          subtype === "rail"
            ? "Railway"
            : kind && kind !== "unknown"
              ? kind.replaceAll("_", " ")
              : subtype;
        if (name || description) {
          const label = document.createElement("span");
          label.textContent = [name, description].filter(Boolean).join(" · ");
          layer.bindTooltip(label);
        }
      },
    }).addTo(offline);
  }
  if (roads || hasLandmarks) {
    const credit = document
      .querySelector("#offline-attribution")
      .innerHTML.trim();
    offline.getAttribution = () => credit;
  }
  const status = document.getElementById("map-status");
  if (location.protocol === "http:" || location.protocol === "https:") {
    const osm = streetLayer().addTo(map);
    osm.on("tileerror", () => {
      status.textContent = roads
        ? "Some street tiles are unavailable. Offline roads are available in Layers."
        : "Some street tiles are unavailable.";
    });
    const layers = L.control
      .layers({ OpenStreetMap: osm }, {}, { collapsed: false })
      .addTo(map);
    if (roads || hasLandmarks)
      layers.addBaseLayer(offline, "Offline station area");
    const aerial = aerialLayer(event, status);
    if (aerial) layers.addBaseLayer(aerial, "Aerial imagery");
    else if (!roads && !hasLandmarks) layers.remove();
    map.on("baselayerchange", () => {
      status.textContent = "";
    });
  } else {
    offline.addTo(map);
    if (!roads && !hasLandmarks)
      status.textContent =
        "Station overlay only. Open this sheet over HTTP for the street map.";
  }
  if (missing_landmarks.length) {
    const note = document.createElement("p");
    note.textContent =
      "Offline layers unavailable: " + missing_landmarks.join(", ") + ".";
    key.after(note);
  }
}
