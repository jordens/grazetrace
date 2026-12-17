"""The CDS I/291 XZ80Q fixed-width release. Angular positions are at J2000."""

import numpy as np

XZ_URL = "https://vizier.cfa.harvard.edu/ftp/cats/I/291/xz80q.dat"
XZ_SHA256 = "908873651416c4dad14c53b838518f6fd9c605821c8db3bd2b4112393f1e29ce"


def read_stars(path, faintest, identifier=None):
    """Read active records with a known catalogue visual magnitude."""
    stars = []
    with path.open(encoding="ascii") as source:
        for line in source:
            mag = line[19:24].strip()
            if not mag or float(mag) > faintest or not line[25:36].strip():
                continue
            xz = int(line[:6])
            names = [
                f"{prefix} {int(value)}"
                for prefix, value in (("ZC", line[147:151]), ("SAO", line[141:147]))
                if value.strip()
            ]
            names.append(f"XZ {xz}")
            if identifier and identifier not in names:
                continue
            ra = 15 * (
                int(line[25:27]) + int(line[27:29]) / 60 + float(line[29:36]) / 3600
            )
            dec = int(line[45:47]) + int(line[47:49]) / 60 + float(line[49:55]) / 3600
            if line[44] == "-":
                dec = -dec
            stars.append(
                {
                    "source": f"XZ80Q {xz}",
                    "identifiers": names,
                    "epoch_year": 2000.0,
                    "ra_deg": ra,
                    "dec_deg": dec,
                    "pm_ra_cosdec_mas_yr": float(line[36:44].strip() or 0)
                    * 150
                    * np.cos(np.radians(dec)),
                    "pm_dec_mas_yr": float(line[55:63].strip() or 0) * 10,
                    "parallax_mas": max(0, int(line[63:66].strip() or 0)) or None,
                    "rv_km_s": float(line[67:73].strip() or 0),
                    "magnitude": float(mag),
                    "magnitude_source": line[24].strip() or "V",
                    "double": line[17].strip(),
                    "variable": line[18].strip(),
                    "component": line[139:141].strip(),
                }
            )
    return stars
