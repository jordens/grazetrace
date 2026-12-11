# Grazetrace follow-on decisions

| Priority | Change | Evidence of completion |
|---|---|---|
| High, independent repair | Give reduction outputs predictable names and coherent failure behavior. | Two dotted base names yield distinct products. A failed second write cannot silently present a mixed pair as a successful reduction. |
| High, after the station slice | Separate scientific products from rendering. Extract observation and station sampling from plotting modules. Request selected-site map and figure products at the application boundary. | A fixed-aperture project-only batch run can issue its result without importing chart code or building a figure. The editor and offline sheet display the same issued station. Array generation can still request the transect it needs. |
| High, when changing placement or zoom | Give the height-to-ground projection one owner. Pass numerical calibration to the view and let the plot own its axes, hit targets and selected extent. | A plotted height maps to the expected offset and back at several supported angles, including a decreasing angle track. Verify the moved pin with its own station solve. |
| Medium | Normalize observation records at import and let SVG and CSV consume the same reduction result. | Preserve reported/adopted disagreement, matching by observer, clipped boundaries, timing tolerances and missing pairs. Both writers expose the same residuals. |
| Medium | Separate selection, pending edits and scientific invalidation. Reuse the same aperture solution across views while its physical inputs and sampling agree. | Profile cold solve, warm selection, response bytes and DOM replacement separately. Exercise a drag, failure, retry and save/reopen. Verify selection preserves absolute contact UTCs and a changed physical input refreshes the result. |
| Exploratory | Try contact-focused limb limits with a return to full extent. Validate mapped contact counts off the reference transect and near pair boundaries. | A scouter can find an outlying feature and distinguish an approximate count guide from a calculated station result. Decide on a map layer after this check. |

Keep the regional survey’s 20 km benchmark, existing distribution and established chart as separate constraints. Revisit package boundaries or a different chart library when a concrete consumer or interaction requires it.
