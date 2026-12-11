"""Format predicted contacts and their uncertainties for the station report."""

import numpy as np

from .campaign import station_radial_rates
from .templating import render_page


def timing_with_uncertainty(value, sigma):
    """Conditional stellar standard uncertainty, in seconds like the value."""
    return f"{value:.2f}" if sigma is None else f"{value:.3f} ± {sigma:.2g}"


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
        self.fresnel = site.get("fresnel_s", missing)

    def contact_row(self, index, tests):
        pair, side = divmod(index, 2)
        mode = self.modes[pair][side]
        error = self.errors[pair][side]
        effects = {"lunar": error["shift_s"] if error else None}
        for key, trial in self.site.get("site_sensitivity", {}).items():
            effects[key] = trial["shift_s"][pair][side] if "shift_s" in trial else None
        rate = self.rates[pair][side] if self.rates is not None else None
        fresnel = self.fresnel[pair][side]
        return {
            "index": index,
            "kind": "R" if side else "D",
            "time": timing_with_uncertainty(
                self.times[index], np.linalg.norm(mode) if mode is not None else None
            ),
            "effects": [
                f"{v:.2g}" if isinstance(v, (float, int)) else v or "—"
                for v in (effects.get(key) for key in tests)
            ],
            "rate": f"{rate:+.1f}" if rate is not None else "—",
            "fresnel": f"{fresnel:.3f}" if fresnel is not None else "—",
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
        return {"duration": duration_text, "peak": peak, "shallow": shallow}

    def group(self, tests, fresnel_length_m):
        rows = []
        # Clipped endpoints bound intervals but have no D/R to report.
        for index in range(
            int(self.clipped_start), len(self.times) - int(self.clipped_end)
        ):
            row = self.contact_row(index, tests)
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


def table_notes(predicted, terrain_terms, *, extrema, slopes, optical):
    notes = []
    notes.append("D = disappearance, R = reappearance.")
    if extrema:
        notes.append(
            "Peak separation is positive during occultation and negative during a clear interval."
        )
    if slopes:
        notes.append("Positive radial rate means the skyline rises past the ray.")
    if optical:
        notes.append(
            "The Fresnel timescale is one Fresnel length divided by the crossing speed normal to the edge. A dash marks an unresolved or irregular crossing."
        )
    if any("stellar_contact_modes_s" in site for site in predicted):
        notes.append(
            "± gives the propagated stellar catalogue 1σ at regular crossings. Duration uses the shared catalogue error at both ends."
        )
    if terrain_terms:
        notes.append(
            "Lunar shift is the larger time displacement for raising or lowering the local skyline by the projected crest pixel’s RMS height error."
        )
        if "turn" in terrain_terms:
            notes.append("“turn” marks a possible change in contact count.")
        if "window" in terrain_terms:
            notes.append("“window” marks a shift beyond the prediction window.")
    warnings = (site.get("terrain_error_warning") for site in predicted)
    notes.extend(dict.fromkeys(warning for warning in warnings if warning))
    return notes


def contact_table(
    predicted, *, active_station=None, fresnel_length_m=None, labels=None
):
    if not predicted:
        return ""
    stations = [StationContacts(site) for site in predicted]
    terrain_terms = {
        entry["shift_s"]
        for station in stations
        for pair in station.errors
        for entry in pair
        if entry is not None
    }
    tests = {}
    if terrain_terms:
        tests["lunar"] = "Lunar shift (s)"
    for key, label in (
        ("height", "Height shift (s)"),
        ("horizontal", "Position shift (s)"),
    ):
        if any(key in site.get("site_sensitivity", {}) for site in predicted):
            tests[key] = label
    groups = [station.group(tests, fresnel_length_m) for station in stations]
    slopes = any(station.rates is not None for station in stations)
    optical = any("fresnel_s" in site for site in predicted)
    extrema = any(
        "penetration_m" in site or "clearance_m" in site for site in predicted
    )
    headers = ["Duration (s)"]
    if slopes:
        headers.append("Radial rate (m/s)")
    if optical:
        headers.append("Fresnel timescale (s)")
    if extrema:
        headers.append("Peak separation (m)")
    headers.extend(tests.values())
    notes = table_notes(
        predicted, terrain_terms, extrema=extrema, slopes=slopes, optical=optical
    )
    if "height" in tests or "horizontal" in tests:
        notes.append(
            "Site shifts give the largest absolute time change among the trials. Height varies up and down. Horizontal trials move the aperture separately east, west, north and south. “changed” marks an ambiguous or missing crossing."
        )
        for site in predicted:
            for key, trial in site.get("site_sensitivity", {}).items():
                description = f"{site['name']} {key} ±{trial['metres']:g} m"
                if trial.get("unavailable"):
                    notes.append(description + " (terrain coverage unavailable).")
                else:
                    counts = sorted(set(trial["counts"]))
                    nominal = 2 * len(site["dark"]) - sum(site.get("clipped", ()))
                    suffix = (
                        " ("
                        + "/".join(map(str, counts))
                        + " contacts in displaced runs)"
                        if counts != [nominal]
                        else ""
                    )
                    notes.append(description + suffix + ".")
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
        optical=optical,
        extrema=extrema,
    )
