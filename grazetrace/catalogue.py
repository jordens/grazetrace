"""Resolve a release-qualified Gaia designation into a portable stellar solution."""

import csv
import re
from datetime import UTC, datetime
from itertools import combinations
from urllib.parse import urlencode
from urllib.request import urlopen

ESA_TAP = "https://gea.esac.esa.int/tap-server/tap/sync"


def tap_rows(endpoint, query):
    url = (
        endpoint
        + "?"
        + urlencode(
            {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": query}
        )
    )
    with urlopen(url, timeout=20) as response:
        rows = csv.DictReader(response.read().decode().splitlines())
        if "source_id" not in (rows.fieldnames or ()):
            raise ValueError(
                "The Gaia archive returned an unreadable catalogue response."
            )
        return url, list(rows)


def dr4_counterparts(source):
    """DR4 neighbours of an identified DR3 target, nearest first."""
    match = re.fullmatch(
        r"Gaia DR3\s+([0-9]{1,19})(?:\s+\([^()]+\))?", source, re.IGNORECASE
    )
    if not match:
        return None
    _, rows = tap_rows(
        ESA_TAP,
        (
            "SELECT source_id,angular_distance,magnitude_difference,probable_match "
            "FROM gaiadr4.dr3_neighbourhood "
            f"WHERE dr3_source_id={match[1]} ORDER BY angular_distance"
        ),
    )
    return rows


def gaia_star(identifier):
    match = re.fullmatch(
        r"(?:(?:Gaia\s+)?DR([34])\s+)?([0-9]{1,19})", identifier.strip(), re.IGNORECASE
    )
    if not match:
        raise ValueError(
            "Enter Gaia DR4 or Gaia DR3 followed by the numeric source ID."
        )
    release, source_id = match.groups()
    release = release or "3"  # Bare IDs have historically selected DR3.
    designation = f"Gaia DR{release} {source_id}"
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
    if release == "4":
        endpoint = ESA_TAP
        table, provider = "gaiadr4.gaia_source", "ESA Gaia Archive"
        columns.extend(
            ("astrometry_origin", "winning_source_id_astro", "unreliable_astrometry")
        )
    else:
        endpoint = "https://irsa.ipac.caltech.edu/TAP/sync"
        table, provider = "gaia_dr3_source", "NASA/IPAC IRSA"
    query = f"SELECT {','.join(columns)} FROM {table} WHERE source_id={source_id}"
    url, rows = tap_rows(endpoint, query)
    if len(rows) != 1 or rows[0]["source_id"] != source_id:
        raise ValueError(f"No record was returned for {designation}.")
    row = rows[0]
    provenance = {
        "provider": f"{provider} · Gaia DR{release}",
        "url": url,
        "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    if release == "4":
        origin = row["astrometry_origin"]
        if origin not in {
            "all_source_astrometry",
            "gaia_source_environment",
            "crowded_field_source",
        }:
            raise ValueError(
                f"{designation} uses {origin} astrometry. Choose a stellar component "
                "with a single-star solution for this prediction."
            )
        provenance.update(
            astrometry_origin=origin,
            winning_source_id_astro=row["winning_source_id_astro"],
        )
        if row["unreliable_astrometry"].lower() in {"true", "1"}:
            provenance["unreliable_astrometry"] = True
    if any(not row[key] for key in axes) or float(row["parallax"]) <= 0:
        raise ValueError(
            "This solver needs proper motion and a positive catalogue parallax. Choose another published solution for this target."
        )
    if any(not row[key] for key in (*errors, *correlations)):
        raise ValueError(f"{designation} has an incomplete astrometric covariance.")
    if not row["radial_velocity"]:
        provenance["assumed"] = ["rv_km_s"]
    return {
        "source": designation,
        "provenance": provenance,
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
