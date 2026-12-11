"""Format predicted contacts and their uncertainties for the station report."""

import math

import numpy as np

from .campaign import contact_indices, station_radial_rates
from .templating import render_page


def timing_with_uncertainty(value, sigma):
    """Conditional stellar standard uncertainty, in seconds like the value."""
    if sigma is None:
        return f"{value:.2f}"
    places = 3
    if sigma > 0:
        exponent = math.floor(math.log10(sigma))
        places = max(0, int(sigma < 3 * 10.0**exponent) - exponent)
    return f"{value:.{places}f}({round(sigma * 10**places)})"


class StationContacts:
    """Format a station's paired D/R endpoints in their original prediction order."""

    def __init__(self, site):
        self.site = site
        self.times = np.ravel(site["dark"])
        self.clipped_start, self.clipped_end = site.get("clipped", (False, False))
        self.rates = station_radial_rates(site)
        missing = [(None, None)] * len(site["dark"])
        self.modes = site.get("stellar_contact_modes_s", missing)
        self.errors = site.get("terrain_contact_errors", missing)

    def contact_row(self, index):
        pair, side = divmod(index, 2)
        mode = self.modes[pair][side]
        rate = self.rates[pair][side] if self.rates is not None else None
        return {
            "index": index,
            "kind": "R" if side else "D",
            "time": timing_with_uncertainty(
                self.times[index], np.linalg.norm(mode) if mode is not None else None
            ),
            "rate": f"{rate:+.1f}" if rate is not None else "—",
        }

    def following_interval(self, index, fresnel_length_m):
        """Duration and signed extremum up to the next contact or window boundary."""
        pair, side = divmod(index, 2)
        next_pair, next_side = divmod(index + 1, 2)
        duration = self.times[index + 1] - self.times[index]
        truncated = self.clipped_end and index + 2 == len(self.times)
        if truncated:
            duration_text = f"≥ {duration:.2f}"
        else:
            start_mode = self.modes[pair][side]
            end_mode = self.modes[next_pair][next_side]
            # Both endpoints respond to the same catalogue perturbation.
            sigma = (
                np.linalg.norm(np.subtract(end_mode, start_mode))
                if start_mode is not None and end_mode is not None
                else None
            )
            duration_text = timing_with_uncertainty(duration, sigma)

        values = self.site.get("clearance_m" if side else "penetration_m", [])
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
                sensitive |= any(
                    "shift_s" in trial and trial["shift_s"][p][k] == "changed"
                    for trial in self.site.get("site_sensitivity", {}).values()
                )
        return {
            "duration": duration_text,
            "peak": peak,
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
            opening += f" · duration ≥ {self.times[1] - self.times[0]:.2f} s"
            if peaks := self.site.get("penetration_m"):
                opening += f" · penetration ≥ {peaks[0]:.1f} m"
            if rows:
                warning += " · " + opening
        return {
            "name": self.site["name"],
            "warning": warning,
            "rows": rows,
            "empty": opening or "No occultation in this window",
        }


def table_notes(predicted, *, extrema, slopes):
    notes = []
    notes.append("D = disappearance, R = reappearance.")
    if extrema:
        notes.append(
            "Peak separation is positive during occultation and negative during a clear interval."
        )
    if slopes:
        notes.append("Positive radial rate means the skyline rises past the ray.")
    if any("stellar_contact_modes_s" in site for site in predicted):
        notes.append(
            "Parentheses give the stellar catalogue 1σ in the last displayed digits. Duration uses the shared catalogue error at both ends."
        )
    return notes


def contact_table(
    predicted, *, active_station=None, fresnel_length_m=None, labels=None
):
    if not predicted:
        return ""
    stations = [StationContacts(site) for site in predicted]
    groups = [station.group(fresnel_length_m) for station in stations]
    slopes = any(station.rates is not None for station in stations)
    extrema = any(
        "penetration_m" in site or "clearance_m" in site for site in predicted
    )
    headers = ["Duration (s)"]
    if slopes:
        headers.append("Radial rate (m/s)")
    if extrema:
        headers.append("Peak separation (m)")
    notes = table_notes(predicted, extrema=extrema, slopes=slopes)
    if any(
        row["interval"] and row["interval"]["sensitive"]
        for group in groups
        for row in group["rows"]
    ):
        notes.append(
            "* A terrain or aperture displacement trial could not follow at least one endpoint of this interval."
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
        headers=headers,
        notes=notes,
        slopes=slopes,
        extrema=extrema,
    )
