"""Format predicted contacts and following intervals for the station report."""

from math import floor

import numpy as np

from .campaign import contact_indices, station_radial_rates
from .templating import display_utc, render_page


def interval_duration(seconds, clipped):
    """Round measured intervals to milliseconds and round lower bounds down."""
    if clipped:
        return f"≥ {floor(seconds * 1000) / 1000:.3f}"
    return f"{seconds:.3f}"


class StationContacts:
    """Format a station's paired D/R endpoints in their original prediction order."""

    def __init__(self, site, track=None):
        self.site = site
        self.times = np.ravel(site["dark"])
        self.clipped_start, self.clipped_end = site.get("clipped", (False, False))
        self.track = track
        self.rates = station_radial_rates(site)
        missing = [(None, None)] * len(site["dark"])
        self.errors = site.get("terrain_contact_errors", missing)

    def angle(self, field, index, instant):
        stored = np.ravel(self.site.get(field, []))
        if index < len(stored):
            value = stored[index]
        elif self.track is not None and instant is not None:
            time, angle = np.asarray(self.track).T[:2]
            value = np.interp(instant, time, angle, left=np.nan, right=np.nan)
        else:
            return "—"
        return f"{round(value, 3) % 360:.3f}" if np.isfinite(value) else "—"

    def contact_row(self, index):
        rate = self.rates[index // 2][index % 2] if self.rates is not None else None
        return {
            "index": index,
            "kind": "R" if index % 2 else "D",
            "time": f"{self.times[index]:.3f}",
            "angle": self.angle("contact_angle_deg", index, self.times[index]),
            "rate": np.format_float_positional(
                rate, precision=2, fractional=False, sign=True, trim="-"
            )
            if rate is not None
            else "—",
        }

    def following_interval(self, index, fresnel_length_m):
        """Duration and signed extremum up to the next contact or window boundary."""
        pair, side = divmod(index, 2)
        next_pair, next_side = divmod(index + 1, 2)
        duration = self.times[index + 1] - self.times[index]
        truncated = self.clipped_end and index + 2 == len(self.times)

        feature = "clearance" if side else "penetration"
        values = self.site.get(feature + "_m", [])
        instants = self.site.get(feature + "_time", [])
        peak = "—"
        shallow = False
        if pair < len(values):
            magnitude = values[pair]
            peak = f"{(-magnitude if side else magnitude):+.1f}"
            if truncated:
                peak = "≥ " + peak
            else:
                shallow = fresnel_length_m is not None and magnitude < fresnel_length_m
        sensitive = False
        if not truncated:
            for p, k in ((pair, side), (next_pair, next_side)):
                error = self.errors[p][k]
                sensitive |= bool(error and error["shift_s"] in ("turn", "window"))
        return {
            "duration": interval_duration(duration, truncated),
            "peak": peak,
            "angle": self.angle(
                feature + "_angle_deg",
                pair,
                instants[pair] if pair < len(instants) else None,
            ),
            "shallow": shallow,
            "sensitive": sensitive,
        }

    def group(self, fresnel_length_m):
        rows = []
        for index in contact_indices(self.site):
            row = self.contact_row(index)
            row["interval"] = (
                self.following_interval(index, fresnel_length_m)
                if index + 1 < len(self.times)
                else None
            )
            rows.append(row)

        surface = self.site.get("sightline", {}).get("surface")
        warning = " · check sightline" if surface and surface["margin"] < 0 else ""
        opening = ""
        if self.clipped_start:
            opening = "dark at window start" if rows else "Dark throughout this window"
            opening += f" · duration {interval_duration(self.times[1] - self.times[0], True)} s"
            if peaks := self.site.get("penetration_m"):
                opening += f" · penetration ≥ {peaks[0]:.1f} m"
                times = self.site.get("penetration_time", [])
                angle = self.angle(
                    "penetration_angle_deg", 0, times[0] if times else None
                )
                if angle != "—":
                    opening += f" at {angle}°"
            if rows:
                warning += " · " + opening
        return {
            "name": self.site["name"],
            "warning": warning,
            "rows": rows,
            "empty": opening or "No occultation in this window",
        }


def contact_table(
    predicted,
    *,
    active_station=None,
    fresnel_length_m=None,
    labels=None,
    tracks=None,
    epoch=None,
):
    if not predicted:
        return ""
    stations = [
        StationContacts(site, (tracks or {}).get(site["name"])) for site in predicted
    ]
    groups = [station.group(fresnel_length_m) for station in stations]
    angles = any(
        station.track is not None or "contact_angle_deg" in station.site
        for station in stations
    )
    extrema = any(
        "penetration_m" in site or "clearance_m" in site for site in predicted
    )
    notes = ["D = disappearance, R = reappearance."]
    if extrema:
        notes.append(
            "Extreme is the largest sampled radial separation between ray and skyline during the interval. Positive in darkness, negative in clear sky."
        )
    if any(
        row["interval"] and row["interval"]["sensitive"]
        for group in groups
        for row in group["rows"]
    ):
        notes.append(
            "* The lunar crest-height trial could not follow at least one endpoint of this interval."
        )
    if any(
        row["interval"] and row["interval"]["shallow"]
        for group in groups
        for row in group["rows"]
    ):
        notes.append(
            "† Peak separation below one Fresnel length. Diffraction can shape the whole interval."
        )
    return render_page(
        "contacts.html",
        groups=groups,
        labels=labels or {},
        active_station=active_station,
        epoch=display_utc(epoch) if epoch else None,
        notes=notes,
        angles=angles,
        rates=any(row["rate"] != "—" for group in groups for row in group["rows"]),
        extrema=extrema,
    )
