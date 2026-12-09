"""Format predicted contacts and their uncertainties for the station report."""

import math

import numpy as np

from .templating import render_page


def timing_with_uncertainty(value, *components):
    """Print stellar and optional terrain terms in the same last-place units."""
    if all(term is None for term in components):
        return f"{value:.2f}"
    exponents = {
        term: math.floor(math.log10(term))
        for term in components
        if isinstance(term, (float, int)) and term > 0
    }
    places = max(
        (
            int(term < 3 * 10.0**exponent) - exponent
            for term, exponent in exponents.items()
        ),
        default=3 if 0 in components else 2,
    )
    places = min(3, places)
    digits = []
    for term in components:
        if term is None:
            digits.append("—")
        elif isinstance(term, str):
            digits.append(term)
        else:
            if term in exponents:
                term = round(term, min(places, 1 - exponents[term]))
            digits.append(str(round(term * 10 ** max(0, places))))
    return f"{round(value, places):.{max(0, places)}f}" + "".join(
        f"({term})" for term in digits
    )


def contact_table(predicted, *, active_station=None, fresnel_length_m=None):
    if not predicted:
        return ""
    terrain_terms = [
        entry["shift_s"]
        for site in predicted
        for pair in site.get("terrain_contact_errors", [])
        for entry in pair
        if entry is not None
    ]
    notes = []
    extrema = any("penetration_m" in s or "clearance_m" in s for s in predicted)
    slopes = any("limb_response_s_per_m" in s for s in predicted)
    headers = ["Duration (s)"]
    if slopes:
        headers.append("Radial rate (m/s)")
    optical = any("fresnel_s" in s for s in predicted)
    if optical:
        headers.append("Fresnel timescale (s)")
    if extrema:
        headers.append("Peak separation (m)")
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
    if terrain_terms:
        notes.append(
            "Parentheses give (stellar 1σ)(terrain shift) in the last digits of contact times. Durations give stellar 1σ only."
        )
        if "turn" in terrain_terms:
            notes.append("“turn” marks a possible change in contact count.")
        if "window" in terrain_terms:
            notes.append("“window” marks a shift beyond the prediction window.")
    elif any(site.get("dark") for site in predicted):
        if any("stellar_contact_modes_s" in site for site in predicted):
            notes.append("Parentheses give stellar 1σ in the last digits.")
        notes.append("Local lunar height errors are unavailable.")
    for warning in dict.fromkeys(
        site.get("terrain_error_warning") for site in predicted
    ):
        if warning:
            notes.append(warning)
    shallow = False
    groups = []
    for site in predicted:
        rows = []
        times = np.ravel(site["dark"])
        clipped_start, clipped_end = site.get("clipped", (False, False))
        missing = [(None, None)] * len(site["dark"])
        modes = site.get("stellar_contact_modes_s", missing)
        for contact_index in range(int(clipped_start), len(times) - int(clipped_end)):
            interval_index, side = divmod(contact_index, 2)
            mode = modes[interval_index][side]
            terms = [np.linalg.norm(mode) if mode is not None else None]
            if terrain_terms:
                error = site.get("terrain_contact_errors", missing)[interval_index][
                    side
                ]
                terms.append(error["shift_s"] if error else None)
            kind = "R" if side else "D"
            row = {
                "kind": kind,
                "time": timing_with_uncertainty(times[contact_index], *terms),
                "index": contact_index,
                "duration": "",
                "peak": "",
            }
            rows.append(row)
            if slopes:
                response = site.get("limb_response_s_per_m", missing)[interval_index][
                    side
                ]
                row["rate"] = f"{-1 / response:+.1f}" if response else "—"
            if optical:
                value = site.get("fresnel_s", missing)[interval_index][side]
                row["fresnel"] = f"{value:.3f}" if value is not None else "—"
            if contact_index + 1 == len(times):
                continue
            duration_s = times[contact_index + 1] - times[contact_index]
            next_interval, next_side = divmod(contact_index + 1, 2)
            next_mode = modes[next_interval][next_side]
            duration_sigma_s = (
                np.linalg.norm(np.subtract(next_mode, mode))
                if next_mode is not None and mode is not None
                else None
            )
            row["duration"] = (
                f"≥ {duration_s:.2f}"
                if clipped_end and contact_index + 2 == len(times)
                else timing_with_uncertainty(duration_s, duration_sigma_s)
            )
            if extrema:
                values = site.get("clearance_m" if side else "penetration_m", [])
                peak = (
                    f"{(-values[interval_index] if side else values[interval_index]):+.1f}"
                    if interval_index < len(values)
                    else "—"
                )
                if clipped_end and contact_index + 2 == len(times) and peak != "—":
                    peak = "≥ " + peak
                elif (
                    fresnel_length_m is not None
                    and interval_index < len(values)
                    and values[interval_index] < fresnel_length_m
                ):
                    peak += " †"
                    shallow = True
                row["peak"] = peak
        surface = site.get("sightline", {}).get("surface")
        warning = " · check sightline" if surface and surface["margin"] < 0 else ""
        opening = ""
        if clipped_start:
            opening = "dark at window start" if rows else "Dark throughout this window"
            opening += f" · duration ≥ {times[1] - times[0]:.2f} s"
            if peaks := site.get("penetration_m"):
                opening += f" · penetration ≥ {peaks[0]:.1f} m"
            if rows:
                warning += " · " + opening
        groups.append(
            {
                "name": site["name"],
                "has_diagnostics": any(
                    key in site
                    for key in (
                        "limb_response_s_per_m",
                        "fresnel_s",
                        "penetration_m",
                        "clearance_m",
                    )
                ),
                "warning": warning,
                "rows": rows,
                "empty": opening or "No occultation in this window",
            }
        )
    if shallow:
        notes.append(
            "† Peak separation below one Fresnel length. Diffraction can shape the whole interval."
        )
    return render_page(
        "contacts.html",
        groups=groups,
        active_station=active_station,
        headers=headers,
        notes=notes,
        slopes=slopes,
        optical=optical,
    )
