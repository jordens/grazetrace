"""Read scouting positions from Occult's published text graze predictions."""

import re
from datetime import UTC, datetime, timedelta

DMS = r"([+-]?)\s*(\d{1,3})\s+(\d{1,2})\s+(\d{1,2}(?:\.\d+)?)"
# Occult and RASC publish English month names in every locale.
MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
ROW = re.compile(
    rf"^\s*{DMS}\s+{DMS}\s+(\d{{1,2}})\s+(\d{{1,2}})\s+(\d{{1,2}}(?:\.\d+)?)(?=\s|$)"
)


def _degrees(sign, degrees, minutes, seconds, limit):
    value = int(degrees) + int(minutes) / 60 + float(seconds) / 3600
    if int(minutes) >= 60 or float(seconds) > 60 or value > limit:
        raise ValueError("Invalid coordinate in the published path")
    return -value if sign == "-" else value


def _positions(table, date, *, annual=False):
    previous = None
    for line in table.splitlines():
        match = ROW.match(line)
        if not match:
            if previous is not None and not annual:
                break
            continue
        values = match.groups()
        lon = _degrees(*values[:4], 180)
        lat = _degrees(*values[4:8], 90)
        hh, mm = map(int, values[8:10])
        when = date.replace(hour=hh, minute=mm, second=0) + timedelta(
            seconds=float(values[10])
        )
        if previous is not None or not annual:
            anchor = previous or date
            when += timedelta(days=round((anchor - when).total_seconds() / 86400))
        previous = when
        row = (lat, lon, when.isoformat().replace("+00:00", "Z"))
        if annual:
            columns = line[match.end() :].split()
            yield (*row, float(columns[0]), float(columns[3]))
        else:
            yield row


def read_path(text):
    target = re.search(r"Grazing Occultation of\s+([^\n]+?)\s+Magnitude\b", text)
    date = re.search(r"Date:\s*(\d{4})\s+(\w{3})\s+(\d+)\s+(\d+)h\s*(\d+)m", text)
    altitude = re.search(r"Nominal site altitude\s+([+-]?[\d.]+)\s*m", text)
    if not (target and date and altitude and "E. Longit." in text):
        raise ValueError(
            "Choose an Occult text graze path with a dated longitude table."
        )
    year, month, day, hour, minute = date.groups()
    start = datetime(
        int(year),
        MONTHS.index(month.title()) + 1,
        int(day),
        int(hour),
        int(minute),
        tzinfo=UTC,
    )
    table = text.split("E. Longit.", 1)[1]
    rows = list(_positions(table, start))
    if not rows:
        raise ValueError(
            "No longitude, latitude and UTC rows found in the Occult path."
        )
    return target[1].strip(), float(altitude[1]), rows


def annual_paths(text):
    """RASC stellar limits with Moon/Sun altitudes at each published position."""
    events = []
    omitted = []
    for block in re.split(r"(?m)^#\s*", text)[1:]:
        header, _, table = block.partition("EAST LONG.")
        event_id, header = header.split(":", 1)
        if "BODY:" in header:
            omitted.append(f"#{event_id} planetary target")
            continue
        date, rest = header.split("STAR:", 1)
        name, phase = rest.split("MOON:", 1)
        month, day, year = date.replace(".", "").replace(",", "").split()
        start = datetime(
            int(year), MONTHS.index(month[:3].title()) + 1, int(day), tzinfo=UTC
        )
        rows = list(_positions(table, start, annual=True))
        if not rows:
            omitted.append(f"#{event_id} has no path positions")
            continue
        ids = re.findall(r"\b(?:SAO|ZC|X)\s+\d+", phase.partition("SPEC.")[0])
        target = " · ".join(
            dict.fromkeys(
                filter(None, [*(" ".join(i.split()) for i in ids), name.strip()])
            )
        )
        limit = re.search(r"(NORTHERN|SOUTHERN) LIMIT", phase)[1].lower()
        mag = float(re.search(r"MAG\.\s*(-?[\d.]+)", phase)[1])
        lit = re.match(r"\s*(\d+)%", phase)
        events.append(
            {
                "target": target,
                "number": int(event_id),
                "identifiers": list(dict.fromkeys(" ".join(i.split()) for i in ids)),
                "companion_note": " ".join(
                    line.strip()
                    for line in header.splitlines()
                    if line.strip().startswith(("STAR IS ", "STAR-CODE "))
                ),
                "limit": limit,
                "date": start.date().isoformat(),
                "magnitude": mag,
                "lit": int(lit[1]) if lit else None,
                "eclipse": "ECLIPSE" in phase.splitlines()[0],
                "rows": rows,
            }
        )
    if not events:
        raise ValueError("This annual table contains no stellar graze paths.")
    return events, omitted
