# Grazetrace design decisions

## Next milestone — open, inspect and edit one issued array

Opening a saved project currently enters the calculation path. Decide whether opening should first show the issued station table, with calculation triggered by an edit or an explicit recalculation. The saved field sheet already serves inspection offline. Keep the regional calendar and its 20 km benchmark independent of this decision.

1. **Read the project once.** Distinguish event seeds, editable project inputs and issued results at import. Use one internal representation for each. Start with the issued array, its time origin and aperture height sources. Resolve historical spellings and credit strings at this boundary. Exercise a current project, an older issued project and an event seed through the existing entry points.
2. **Separate selection from physical changes.** Give the editor one accepted project, one selected station and a pending aperture edit. A station change can request its skyline or terrain detail. An edit can invalidate predictions or require more DEM coverage. Verify cold selection, revisit, failed move, retry and save/reopen, including absolute contact UTCs, changed inputs, response bytes and DOM replacement.
3. **Choose where to support a different stellar solution.** Proposed default: resolve the component at target entry or published-event import and show the adopted solution in prediction details. Decide whether observers need a same-array comparison action there. A comparison creates a distinct project and must distinguish aliases of the original target from identifiers verified for the selected component.

## Reduction

Use one per-observer group of normalized contact records for matching, skyline sampling, CSV and the residual plot. Preserve reported and adopted D/R, timing tolerance, unmatched records and clipped boundaries. Verify the table and plotted residuals against the same issued station. Fix the separate output-path issue when working on the writers: dotted base names must remain distinct and a failed write must be reported without presenting mixed products as a completed pair.
