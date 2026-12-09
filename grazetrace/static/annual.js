/* exported visibleInterval, nearestFraction, candidateStretch */

// Fractions of the published segment that satisfy both altitude limits.
function visibleInterval(start, end, cuts) {
  let first = 0;
  let last = 1;
  for (const [a, b] of [
    [start[3] - cuts.moon, end[3] - cuts.moon],
    [cuts.sun - start[4], cuts.sun - end[4]],
  ]) {
    if (a < 0 && b < 0) return null;
    if (a < 0) first = Math.max(first, a / (a - b));
    if (b < 0) last = Math.min(last, a / (a - b));
  }
  return first <= last ? [first, last] : null;
}

// Project the search origin onto the segment in its local east/north plane.
function nearestFraction(start, end, origin, [first, last]) {
  if (!origin) return first;
  const longitudeScale = Math.cos((origin.lat * Math.PI) / 180);
  const east = (end[1] - start[1]) * longitudeScale;
  const north = end[0] - start[0];
  const lengthSquared = east * east + north * north;
  if (!lengthSquared) return first;
  const deltaLongitude = ((origin.lng - start[1] + 540) % 360) - 180;
  const projection =
    deltaLongitude * longitudeScale * east + (origin.lat - start[0]) * north;
  return Math.max(first, Math.min(last, projection / lengthSquared));
}

function candidateStretch(event, origin, cuts) {
  if (event.magnitude > cuts.mag) return null;
  if (cuts.lit < 100 && (event.lit === null || event.lit > cuts.lit))
    return null;

  let best = null;
  for (const [index, start] of event.rows.entries()) {
    // At a gap in the one-degree RASC table, only the published site is known.
    const next = event.rows[index + 1];
    const end = next && Math.abs(next[1] - start[1]) <= 1.001 ? next : start;
    const interval = visibleInterval(start, end, cuts);
    if (!interval) continue;
    const fraction = nearestFraction(start, end, origin, interval);
    const mix = (a, b) => a + fraction * (b - a);
    const latitude = mix(start[0], end[0]);
    const longitude = mix(start[1], end[1]);
    const km = origin ? origin.distanceTo([latitude, longitude]) / 1000 : 0;
    if (km > cuts.radius || (best && km >= best.km)) continue;

    const utc = new Date(
      mix(Date.parse(start[2]), Date.parse(end[2])),
    ).toISOString();
    best = {
      position: [latitude, longitude, utc],
      km,
      moon: mix(start[3], end[3]),
      sun: mix(start[4], end[4]),
    };
    if (!origin) break;
  }
  return best;
}
