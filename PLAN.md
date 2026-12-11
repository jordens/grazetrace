# One station from prediction to reduction

## First milestone

For one named telescope at a resolved WGS84 aperture, calculate its contacts, issue the existing project file, reopen it, and compare a recording with the issued prediction. The batch calculation, station table and reduction must agree on which instrument, clock, model and contacts they mean. Start with an explicitly placed station. Array placement and regional search have independent inputs and precision requirements.

### Scientific contract

| Boundary | Owner and meaning |
|---|---|
| Event inputs | Prepare the propagated star at the event epoch, verify the ephemeris, Earth-orientation and terrain inputs, and resolve the ray-model identifier and pressure prescription once. Keep open resources with the session or batch operation. |
| Station solve | Given the prepared model, resolved aperture and sampling, locate the station passage and evaluate signed clearance in metres at reception UTCs. Expose that same evaluation to reduction for arbitrary observation UTCs. A sensitivity trial uses the nominal UTC window at the displaced aperture. |
| Station result | Keep the local samples and attaining depths in memory. Carry the local clock origin explicitly. A dark interval can end at a window boundary. Enumerate actual D/R contacts from the intervals with their original endpoint indices so timings, diagnostics, chart selections and clipped intervals stay aligned. Preserve shared stellar modes where duration differences use their covariance. |
| Issue and reopen | Convert local seconds to the campaign epoch once at the output boundary. Preserve the existing portable JSON layout, station names, aperture provenance and available diagnostics. Centralize legacy field interpretation in the reader. Keep dense samples with the live calculation and derive them on demand after reopening. |
| Reduce | Match reported and adopted kinds against the stored contact UTCs. Evaluate ray minus skyline at the actual observed UTC with the issued model. Keep unmatched observations in the height analysis. Registered plotting time and the floored UTC minute are display coordinates. Report the two residuals with their signs and units. |

### Two shippable changes

1. **Fix replay first.** Drive `grazetrace reduce` from an issued project and a small observation file. Bind clearance evaluation to the declared ray model and its verified inputs. Support historical vacuum replay only where equivalence can be demonstrated. For unknown or unreproducible models, identify the problem before writing the combined reduction and direct the observer to an explicit new prediction. A readable historical project should still open for inspection.
2. **Give the station calculation one owner.** Build on `ContactScan`, `StationPass` and `StationTimeline`. Move the assembled scientific result out of the loop in `forecast()`. Resolve terrain-derived aperture height before solving; keep its source and displacement assumptions available for diagnostics. Keep campaign offset, active-site sightline, chart limits and synoptic tracks with the consumers that need them. Let the project writer and the contact table consume the same endpoint semantics. Keep the existing batch, browser and JSON entry points.

**Acceptance.** Use the public Paint Rock recording and existing native-terrain replay for the numerical baseline. Extend coverage along the CLI issue/reopen/reduce path. An observation at an issued UTC must give zero timing residual when matched to that contact. Check its recomputed clearance independently against the model-sensitive benchmark tolerance. Exercise the unsupported-model branch before any output is written. Use a small clipped-window case for endpoint identity, a reviewed D/R correction and an unmatched observation for residual coverage. Check source and units for an optional diagnostic through export and reopen. Reuse the distant-station selection test for invariance of absolute contact UTC under a change of active station or campaign time origin. Stop for review when these checks pass and normal callers use the station result.

## Follow-on decisions

| Priority | Change | Evidence of completion |
|---|---|---|
| High, independent repair | Give reduction outputs predictable names and coherent failure behavior. | Two dotted base names yield distinct products. A failed second write cannot silently present a mixed pair as a successful reduction. |
| High, after the station slice | Separate scientific products from rendering. Extract observation and station sampling from plotting modules. Request selected-site map and figure products at the application boundary. | A fixed-aperture project-only batch run can issue its result without importing chart code or building a figure. The editor and offline sheet display the same issued station. Array generation can still request the transect it needs. |
| High, when changing placement or zoom | Give the height-to-ground projection one owner. Pass numerical calibration to the view and let the plot own its axes, hit targets and selected extent. | A plotted height maps to the expected offset and back at several supported angles, including a decreasing angle track. Verify the moved pin with its own station solve. |
| Medium | Normalize observation records at import and let SVG and CSV consume the same reduction result. | Preserve reported/adopted disagreement, matching by observer, clipped boundaries, timing tolerances and missing pairs. Both writers expose the same residuals. |
| Medium | Separate selection, pending edits and scientific invalidation. Reuse the same aperture solution across views while its physical inputs and sampling agree. | Profile cold solve, warm selection, response bytes and DOM replacement separately. Exercise a drag, failure, retry and save/reopen. Verify selection preserves absolute contact UTCs and a changed physical input refreshes the result. |
| Exploratory | Try contact-focused limb limits with a return to full extent. Validate mapped contact counts off the reference transect and near pair boundaries. | A scouter can find an outlying feature and distinguish an approximate count guide from a calculated station result. Decide on a map layer after this check. |

Keep the regional survey’s 20 km benchmark, existing distribution and established chart as separate constraints. Revisit package boundaries or a different chart library when a concrete consumer or interaction requires it.
