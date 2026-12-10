/* global L */
/* exported stationKml */

function stationKml(title, stations, guide, corridor) {
  const ns = "http://www.opengis.net/kml/2.2";
  const xml = document.implementation.createDocument(ns, "kml", null);
  function element(parent, tag, text) {
    const child = xml.createElementNS(ns, tag);
    if (text !== undefined) child.textContent = text;
    parent.appendChild(child);
    return child;
  }
  const doc = element(xml.documentElement, "Document");
  element(doc, "name", title);
  element(
    doc,
    "description",
    document.querySelector('meta[name="generator"]').content,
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
      "Aperture height above ellipsoid: " +
        site.height +
        " m" +
        (source ? " (" + source + ")" : ""),
    );
    const pin = element(mark, "Point");
    if (Number.isFinite(site.height_above_ground_m)) {
      element(pin, "altitudeMode", "relativeToGround");
      coordinates(pin, [[...position, site.height_above_ground_m]]);
    } else coordinates(pin, [position]);
    if (site.sightline) {
      const { azimuth, altitude, end } = site.sightline;
      line(
        bearings,
        site.name,
        [position, end],
        "ff70603d",
        "At closest approach: azimuth " +
          azimuth[1].toFixed(2) +
          "°, altitude " +
          altitude[1].toFixed(2) +
          "°.",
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
  if (guide?.points.length)
    line(guides, "Reference transect", guide.points, "ff756647");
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
