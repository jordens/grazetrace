# Grazetrace architecture plan

## Next outcome

Make the reduction of an issued station prediction reproducible from its declared ray model and reference inputs. Use that change as the first small test of the boundary between scientific results, file formats and presentation.

Scores below measure priority from 1 to 5. A 5 affects interpretation or safe reuse of issued results. A 4 increases the cost or risk of ordinary changes. A 3 needs a demonstrated user benefit before expanding the implementation.

| Priority | Open issue | Decision or acceptance check |
|---|---|---|
| 5 | Reduction reads issued contact UTCs and independently recomputes radial residuals. The recomputation ignores the issued ray-model identifier. | Honor the supported model or explicitly require a new prediction. Exercise an issued vacuum model, the current atmospheric model and an unknown identifier. Verify a known contact with both the time and height residual. |
| 4 | An event, editable project, issued prediction and live report travel as overlapping dictionaries. Optional keys determine which operations are valid. | Start with one station result shared by forecasting, the issued-project writer and the reduction reader. Keep existing JSON and CLI inputs readable. A round trip must preserve the clock, aperture, clipping, contact identity and available uncertainties. |
| 4 | Forecast orchestration owns solver setup, the station loop, uncertainty reporting inputs, plot geometry and serialization. | Move the station solve behind one interface using the existing scan, pass and timeline objects. Keep arrays in numerical units until a writer or renderer needs a conversion. A project-only call should run without importing chart code. |
| 4 | Placement on the map depends on scaling reconstructed inside the HTML view from figure limits. Zoom, count guides and future map overlays can disagree about a coordinate. | Give the numerical projection one owner. Let the figure own its axes and hit targets. Check a ground offset to plotted height and back at several supported angles, including a decreasing angle track. Verify the moved pin with its own station solve. |
| 4 | Reduction writes SVG and CSV sequentially. Dotted output stems can collide and a failed second write can leave products from different runs. | Specify the output naming rule and failure behavior. Exercise distinct dotted base names and a failed write with existing products present. |
| 3 | Observation import, pairing, residual computation, plotting and CSV export share mutable dictionaries and parallel lists. | Normalize a record once at the reader. Return scientific results that both writers consume. Cover a raw/adopted disagreement, an unmatched contact, a clipped interval and two observers with a public or synthetic fixture. |
| 3 | Station edits span browser draft state, cached reports, persisted project state and calculation status. | Keep one owner for each. Measure cold solve, warm selection, response bytes and DOM replacement separately before changing cache policy or response format. Preserve immediate drag feedback, failure recovery, save/reopen and offline export. |
| 3 | Broad limb-axis limits obscure fine contacts. The contact-count map experiment covers one local transect. | Try contact-focused limits with a discoverable return to the full extent on the existing chart. Compare the count guide with direct off-transect station solutions and near contact-pair boundaries before adding a map layer. |

## Order of work

1. **Establish the reduction contract.** Reproduce the model mismatch and the output-name collision through the CLI. Correct them independently. Use the fixed-site benchmarks to distinguish a changed interface from a changed physical prediction.
2. **Extract one vertical slice.** Start at `ContactScan.at_station` and follow a result through the station table and portable project. Use a small result type for the station identity, time basis, intervals and associated measurements where these travel together. Let `campaign.py` own legacy field translation at the boundary. Keep `PlanningSession` responsible for resources and cache lifetime. Stop here and review whether a new diagnostic can reach both consumers without another parallel field-selection path.
3. **Separate computation from presentation at real call sites.** Move observed-profile computation out of the plotting module. Let the batch and web entry points request numerical results from the same service, and ask for maps and figures explicitly. Give placement projection a contract before restructuring the long plotting functions. Check project-only batch, desktop editor, standalone field sheet and reduction against the same issued station. Compare contact order, UTCs, clipped ends and map-click coordinates.
4. **Reassess the frontends.** Follow one station edit and one calendar-to-scout handoff. Consolidate only the state or transformations duplicated on those paths. The regional survey has a distinct precision target and reference benchmark. Reorganize its generator and page rendering independently if changes there warrant it.

Use one distribution and the current entry points through these stages. Defer a package split or chart-library replacement until there is an independently useful consumer or a measured interaction problem that the smaller changes leave unresolved.
