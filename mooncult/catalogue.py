"""Resolve an exact Gaia DR3 source into a portable stellar solution."""

import csv
import re
from datetime import UTC, datetime
from itertools import combinations
from urllib.parse import urlencode
from urllib.request import urlopen


def gaia_star(identifier):
    match = re.fullmatch(
        r"(?:Gaia DR3\s+)?([0-9]{1,19})", identifier.strip(), re.IGNORECASE
    )
    if not match:
        raise ValueError("Enter a Gaia DR3 numeric source ID.")
    source_id = match[1]
    axes = ["ra", "dec", "parallax", "pmra", "pmdec"]
    errors = [name + "_error" for name in axes]
    correlations = [f"{a}_{b}_corr" for a, b in combinations(axes, 2)]
    columns = [
        "source_id",
        "ref_epoch",
        *axes,
        "radial_velocity",
        *errors,
        *correlations,
    ]
    query = (
        f"SELECT {','.join(columns)} FROM gaia_dr3_source WHERE source_id={source_id}"
    )
    url = "https://irsa.ipac.caltech.edu/TAP/sync?" + urlencode(
        {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": query}
    )
    with urlopen(url, timeout=20) as response:
        row = next(csv.DictReader(response.read().decode().splitlines()), None)
    if not row or row.get("source_id") != source_id:
        raise ValueError("No matching Gaia DR3 record was returned.")
    if any(not row[key] for key in axes) or float(row["parallax"]) <= 0:
        raise ValueError(
            "This solver needs proper motion and a positive catalogue parallax. Choose another published solution for this target."
        )
    return {
        "source": "Gaia DR3 " + source_id,
        "provenance": {
            "provider": "NASA/IPAC IRSA · Gaia DR3",
            "url": url,
            "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            **({"assumed": ["rv_km_s"]} if not row["radial_velocity"] else {}),
        },
        "epoch_year": float(row["ref_epoch"]),
        "ra_deg": float(row["ra"]),
        "dec_deg": float(row["dec"]),
        "pm_ra_cosdec_mas_yr": float(row["pmra"]),
        "pm_dec_mas_yr": float(row["pmdec"]),
        "parallax_mas": float(row["parallax"]),
        "rv_km_s": float(row["radial_velocity"] or 0),
        "astrometry_errors": [float(row[key]) for key in errors],
        "astrometry_correlations": [float(row[key]) for key in correlations],
    }
