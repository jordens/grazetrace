/* global L */
/* exported stationKml, stationWindow */

function stationWindow(epoch, site) {
  if (!site.window || !Number.isFinite(Date.parse(epoch))) return "";
  const bounds = site.window.map((offset, i) => {
    const instant = Date.parse(epoch) / 1000 + offset;
    return new Date(
      (i ? Math.ceil(instant) : Math.floor(instant)) * 1000,
    ).toISOString();
  });
  return (
    "Prediction window " +
    bounds[0].slice(0, 19).replace("T", " ") +
    "–" +
    (bounds[0].slice(0, 10) === bounds[1].slice(0, 10)
      ? bounds[1].slice(11, 19)
      : bounds[1].slice(0, 19).replace("T", " ")) +
    " UTC"
  );
}

function stationKml(event, stations, guide, corridor) {
  const ns = "http://www.opengis.net/kml/2.2";
  const xml = document.implementation.createDocument(ns, "kml", null);
  function element(parent, tag, text) {
    const child = xml.createElementNS(ns, tag);
    if (text !== undefined) child.textContent = text;
    parent.appendChild(child);
    return child;
  }
  const doc = element(xml.documentElement, "Document");
  element(doc, "name", event.epoch.slice(0, 10) + " · " + event.title);
  const issue = event.prediction?.provenance;
  element(
    doc,
    "description",
    [
      document.querySelector('meta[name="generator"]').content,
      issue?.computed_utc && "Calculated " + issue.computed_utc,
      issue?.replay_sha256 && "Prediction inputs " + issue.replay_sha256,
    ]
      .filter(Boolean)
      .join("\n"),
  );
  function folder(name) {
    const group = element(doc, "Folder");
    element(group, "name", name);
    return group;
  }
  function placemark(parent, name, description) {
    const mark = element(parent, "Placemark");
    element(mark, "name", name);
    if (description) element(mark, "description", description);
    return mark;
  }
  function coordinates(geometry, points) {
    element(
      geometry,
      "coordinates",
      points
        .map(([lat, lon, height]) =>
          [L.Util.wrapNum(lon, [-180, 180], true), lat, height]
            .filter((v) => v !== undefined)
            .join(","),
        )
        .join(" "),
    );
  }
  function line(parent, name, points, color, description) {
    const mark = placemark(parent, name, description);
    const style = element(element(mark, "Style"), "LineStyle");
    element(style, "color", color); // KML uses alpha, blue, green, red.
    element(style, "width", "2");
    const geometry = element(mark, "LineString");
    element(geometry, "tessellate", "1");
    coordinates(geometry, points);
    return mark;
  }
  const pins = folder("Stations");
  const bearings = folder("Stellar bearings · 200 m on the ground");
  const guides = folder("Placement guides");
  for (const [i, site] of stations.entries()) {
    const position = [site.latitude, site.longitude];
    const source =
      site.height_source === "reference"
        ? "Event reference height"
        : site.height_source;
    const mark = placemark(
      pins,
      site.name,
      [
        "Aperture height above ellipsoid: " +
          site.height +
          " m" +
          (source ? " (" + source + ")" : ""),
        stationWindow(event.timeline_epoch, site),
        site.sightline &&
          "Star at closest approach · azimuth " +
            site.sightline.azimuth[1].toFixed(2) +
            "°, altitude " +
            site.sightline.altitude[1].toFixed(2) +
            "°",
      ]
        .filter(Boolean)
        .join("\n"),
    );
    const pin = element(mark, "Point");
    if (Number.isFinite(site.height_above_ground_m)) {
      element(pin, "altitudeMode", "relativeToGround");
      coordinates(pin, [[...position, site.height_above_ground_m]]);
    } else coordinates(pin, [position]);
    if (site.sightline) {
      const { end, surface } = site.sightline;
      line(bearings, site.name, [position, end], "ff70603d");
      if (surface?.point && surface.margin < 0)
        coordinates(
          element(
            placemark(bearings, site.name + " · mapped obstruction"),
            "Point",
          ),
          [surface.point],
        );
    }
    if (guide?.station_parallels?.[i])
      line(
        guides,
        site.name + " · along track",
        guide.station_parallels[i],
        "ff756647",
      );
  }
  if (guide?.points.length) {
    line(
      guides,
      "Cross-track transect",
      guide.points,
      "ff756647",
      "Vertices follow increasing cross-track offset.",
    );
    const zero = guide.offsets.indexOf(0);
    if (zero >= 0)
      coordinates(element(placemark(guides, "Cross-track zero"), "Point"), [
        guide.points[zero],
      ]);
    if (guide.offsets.at(-1) > 0)
      coordinates(
        element(
          placemark(
            guides,
            "+" + Math.round(guide.offsets.at(-1)) + " m cross-track",
          ),
          "Point",
        ),
        [guide.points.at(-1)],
      );
  }
  if (guide?.scan) {
    const scan = guide.scan;
    const group = folder("Lunar limb scan");
    const utc = scan.points.map(([, , seconds]) =>
      new Date(
        Date.parse(scan.epoch) + Math.round(seconds * 1000),
      ).toISOString(),
    );
    const mark = line(
      group,
      "Lunar limb scan",
      scan.points.map(([lat, lon]) => [lat, lon]),
      "ff682580",
      "Successive reception times at ellipsoidal aperture height " +
        scan.height_m.toFixed(1) +
        " m. Occulted toward " +
        scan.dark_bearing.toFixed(1) +
        "° true.",
    );
    const extra = xml.createElementNS(ns, "ExtendedData");
    mark.insertBefore(extra, mark.lastElementChild);
    const data = element(extra, "Data");
    data.setAttribute("name", "vertexUtc");
    element(data, "value", utc.join(" "));
    for (const i of new Set([0, Math.floor(utc.length / 2), utc.length - 1])) {
      const [lat, lon] = scan.points[i];
      coordinates(
        element(
          placemark(group, utc[i].slice(11, -1) + " UTC", utc[i]),
          "Point",
        ),
        [[lat, lon]],
      );
    }
  }
  if (corridor?.nodes.length >= 2) {
    const regional = folder("Regional scouting");
    const nodes = corridor.nodes;
    line(
      regional,
      "Mean-limb graze limit",
      nodes.map((n) => n.centre),
      "ff785f30",
      "Sites where the star just grazes the smooth reference Moon. Times of closest approach run from " +
        nodes[0].epoch +
        " to " +
        nodes.at(-1).epoch +
        " along the line.",
    );
    const outline = [
      ...nodes.map((n) => n.low),
      ...nodes.map((n) => n.high).reverse(),
      nodes[0].low,
    ];
    line(
      regional,
      "Estimated multi-contact band",
      outline,
      "ff6b5624",
      "Interpolated between regional transects. Minimum selected crossing count: " +
        corridor.minimum_crossings +
        ".",
    );
    const ticks = element(regional, "Folder");
    element(ticks, "name", "Central graze · UTC");
    element(ticks, "visibility", "0");
    for (const i of new Set([
      0,
      Math.floor(nodes.length / 2),
      nodes.length - 1,
    ])) {
      const node = nodes[i];
      const mark = placemark(
        ticks,
        node.epoch.slice(11, 19) + " UTC",
        node.epoch,
      );
      coordinates(element(mark, "Point"), [node.centre]);
    }
  }
  return new Blob([new XMLSerializer().serializeToString(xml)], {
    type: "application/vnd.google-earth.kml+xml",
  });
}
