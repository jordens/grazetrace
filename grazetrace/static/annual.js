/* exported segmentInterval, nearestFraction, candidateStretch */

// Clip all constrained columns at the same interpolation fraction.
function segmentInterval(start, end, ranges) {
  let lo = 0,
    hi = 1;
  for (let k = 0; k < ranges.length; k++) {
    if (!ranges[k]) continue;
    const [min, max] = ranges[k],
      d = end[k] - start[k];
    if (!d) {
      if (start[k] < min || start[k] > max) return null;
    } else {
      const a = (min - start[k]) / d,
        b = (max - start[k]) / d;
      lo = Math.max(lo, Math.min(a, b));
      hi = Math.min(hi, Math.max(a, b));
      if (lo > hi) return null;
    }
  }
  return [lo, hi];
}

// Project the search origin onto the segment in its local east/north plane.
function nearestFraction(start, end, origin, [first, last]) {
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

function candidateStretch(event, origin, cuts, ranges) {
  if (event.magnitude > cuts.mag) return null;
  if (cuts.lit < 100 && (event.lit === null || event.lit > cuts.lit))
    return null;

  let best = null;
  const parts = [];
  for (const [index, start] of event.rows.entries()) {
    // At a gap in the one-degree RASC table, only the published site is known.
    const next = event.rows[index + 1];
    const end = next && Math.abs(next[1] - start[1]) <= 1.001 ? next : start;
    const interval = segmentInterval(start, end, ranges);
    if (!interval) continue;
    const point = (f) => [
      start[0] + f * (end[0] - start[0]),
      start[1] + f * (end[1] - start[1]),
    ];
    const [lo, hi] = interval;
    const previous = parts.at(-1);
    const p = point(lo),
      q = point(hi);
    if (!previous || previous.at(-1)[0] !== p[0] || previous.at(-1)[1] !== p[1])
      parts.push([p]);
    if (p[0] !== q[0] || p[1] !== q[1]) parts.at(-1).push(q);
    const fraction = nearestFraction(start, end, origin, interval);
    const mix = (a, b) => a + fraction * (b - a);
    const latitude = mix(start[0], end[0]);
    const longitude = mix(start[1], end[1]);
    const km = origin.distanceTo([latitude, longitude]) / 1000;
    if (best && km >= best.km) continue;

    const utc = new Date(
      mix(Date.parse(start[2]), Date.parse(end[2])),
    ).toISOString();
    best = {
      position: [latitude, longitude, utc],
      km,
      moon: mix(start[3], end[3]),
      sun: mix(start[4], end[4]),
    };
  }
  return best && { ...best, parts };
}
