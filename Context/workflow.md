# From an idea to a physical object

## Handoff and requirements

Read local preferences, the device card and the target project's latest handoff. Run `printlab context` and read current materials. Each object uses a stable project ID. Record purpose, measured dimensions, available accessories, protected interfaces, appearance and acceptance criteria in `brief.md`; record choices and changes in `decisions.md`.

After the user chooses to make the object, use `printlab shop confirm / sync` to collect nonprinted components in the shared shopping list. Check specifications, quantities, stock and the author's instructions. The user decides purchases.

## Choose a track

Select the simplest track that meets the requirements; record it in the project's brief or decisions. The tracks share the same project, revision, review and printing records.

| Track | Use when | Preparation |
| --- | --- | --- |
| A — Functional CAD | Dimensions, mating interfaces or structural function determine the part | Confirm measurements, model the functional geometry, then show actual views and critical dimensions. AI concepts and four concept-view sets are unnecessary. |
| B — Appearance and remix | The user is choosing a new shape or changing an existing model's appearance | Follow `image-to-print.md`: choose a shape and a spatial interpretation, or explicitly choose its function-first alternative. Protect required interfaces independently. |
| C — Existing model | An external model will be used without geometry changes | Archive the original with its hash, source, author and known license; register the project and a controlled revision, then inspect it using the actual device/material configuration. No new concept selection is needed. |

Continue a project's confirmed choices. A small dimensional or color adjustment does not automatically require another complete concept round; reassess the geometry, appearance and checks it actually affects. Source models, reference photos and generated concepts have different roles and should be labeled accordingly.

## Shape and spatial interpretation

For track B's standard route, generate comparable single-image concepts. The user selects one; then provide four sets of front, right and top views of that same design and let the user select a complete set. Save images, hashes, prompts, choices and key features. Resolve inconsistent views before proceeding. A low-detail spatial draft can clarify occlusion when needed. The optional function-first route validates interfaces before applying a confirmed style card; its explicit concept-view waiver never waives actual-model review. See `image-to-print.md`.

## Actual modeling

Text-to-CAD/build123d can support parametric structures and interfaces; continue existing CadQuery sources, and use Blender where appropriate for organic surfaces. Export views from real geometry and compare them with the selected target. Label assumed dimensions and check critical fits first. Selecting an image confirms the intended appearance only.

Retain the master script, parameters, inputs, sources, millimeter units and export records. Test pieces and finished parts use the same interface geometry. Rebuild affected outputs after changing shared parameters. See `cad-master-design.md`.

## Existing originals and display assets

Archive downloaded models by content hash, verify the copy and preserve the original download. Keep multi-file bundles intact. Record the archived path, SHA-256, source URL, author, version and known license under the project's `Sources/`; unknown provenance remains unknown. Use `printlab archive-models --source DIRECTORY` and its current `--help`, rather than assuming a fixed downloads or workspace path.

`printlab ingest-model --help` imports STEP/STL/3MF geometry into a new revision and creates mesh checks, a GLB and real-model previews. **This is a geometry import:** it combines imported meshes and creates a geometry-only 3MF. It does not preserve an author's editable object/color assignments, material profiles, modifiers, plate layout or sliced G-code. Preserve the full original separately and use the controlled editable-project route when those features must be retained. STEP/STL dimensions must be checked; import success is not proof of the intended units or fit.

Before final slicing or prepared registration, ensure `Exports/vNNN/model.glb` and `Preview/vNNN/cover.png` are present and usable for the current version. Missing display assets may be derived from that version's frozen geometry; do not replace existing model or slice bytes. Verify the displayed geometry and orientation. File existence/nonzero size alone does not prove that a preview matches the source or that an external dashboard loaded it.

## Colors and final manufacture

During design, read `printlab colors get PROJECT_ID` before proposing materials. Use the [design colors protocol](../docs/DESIGN_COLORS.md) and the workspace's `colors_*` MCP tools or CLI to define concept parts, propose inventory-based palettes and reread the user's confirmed design. Preserve named mesh nodes and recheck after geometry changes. A color confirmation does not authorize printing.

Read current materials and actual loaded slots. Plan colors, part splits and surfaces using the user's choices. Show color choices on the actual model where possible; identify material names, colors and loaded/unloaded status. Evaluate orientation, support contact and removal access, color changes, nozzle roles and total time. Actually slice promising alternatives before choosing. See `x2d-final-review.md`.

Deliver editable sources, geometry 3MF, the official Bambu project, sliced package and source records, clearly identifying each file's purpose. Read Bambu profiles from the user's installed official Studio and check the actual printer, nozzle, plate, material and AMS mapping. A generic material family does not establish the identity of a specialized support material.

## Preparation and printing

All tracks reach a controlled `J...` task through `printlab slice`; a model, import or preview is not a ready-to-send slice. Tasks that are not yet being printed may enter the prepared list with their version, materials, accessories, estimated time and usage. Before starting, check live device state and existing tasks, obtain approval for the specific job and confirm the plate is currently clear. Approval binds the file SHA, device and material mapping; changes require rechecking. The existing 30-minute plate-clear/approval checks remain in effect.

Use `printlab dispatch-plan --help` to assess the actual machine, feeding route and user permission choices. Preserve existing account/cloud features unless the user chooses a different mode. Route advice and tool availability are not live printing readiness. The native workbench route currently targets X2D with a separately installed, hash-locked helper/toolchain and supported device/firmware. The public package does not bundle that private native toolchain; missing dependencies block native sending. Its presence is not a promise of native sending on every printer.

Official Studio and supported native/queue routes use the same task binding, approval and single-dispatch records. For Studio, diagnose support before opening or controlling windows; see `official-studio-dispatch.md`. Reconcile unknown upload, queue or send results before retrying or switching routes. After each plate, physically remove the part and clear the plate before continuing. See `docs/PRINTING.md` from the workspace root.

## Physical feedback and continuation

Record sending, device activity, actual extrusion, first layer, machine completion and physical acceptance separately. Inspect dimensions, assembly, feel, strength, support removal and defects. Associate user feedback with the actual version and material; preserve failed-part causes and uncertainty.

Material remaining may come from device reports, inventory estimates or weighing; identify the source. A software value of 100% does not establish a full physical spool. Implausible jumps or conflicting usage records require verification before treating the supply as sufficient. Do not silently convert unknown quantity into a measured amount.

Save a handoff every session and continue the same project. Share portable lessons with conditions and uncertainty as described in `lessons.md`; retain personal taste, exact machine recipes and private records locally.
