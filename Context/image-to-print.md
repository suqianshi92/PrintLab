# Appearance design and function-first styling

## Scope

This is track B in `workflow.md`, for a new appearance or shape-changing adaptation. Track A's dimension-driven functional pieces and track C's unchanged existing models do not require AI concepts. Continue existing selections; assess small dimensional, color or local edits according to their impact.

## Standard route: two image selections

1. Establish purpose, dimensions, device and material constraints, then offer comparable single-image shape concepts.
2. Let the user select one. Preserve all candidates, the chosen image, prompts, sources, hashes and original feedback. Identify silhouettes, surfaces, openings and proportions that must be retained.
3. Provide four three-view sets of the selected shape, normally front, right and top, with consistent coordinates and scale. All sets represent the same design; inspect each set's orientations and occlusion. View labels alone do not establish distinct orthogonal views.
4. Let the user select a complete set and save both choices in `Review/design-target.json`. Show and resolve specific inconsistencies. A low-detail spatial draft may generate true orthographic views; label inferred rear/interior geometry. Do not mix unrelated views from different candidate sets.
5. Build the actual model against the chosen target. Original models and measurements constrain mating interfaces; the selected target controls appearance. Export views, an oblique view and necessary sections from the same geometry and inspect deviations.
6. Check interfaces, hole positions, tolerances, wall thickness, insertion paths and loads. Use a test piece derived from the same source where needed. Treat an image-generated mesh as a shape candidate.
7. Confirm colors and materials, create the final 3MF, complete the manufacturing review and slicing, obtain current task-specific print confirmation, then inspect the physical result.

## Optional route: function first, then a style card

Use this route when interface fit or structural geometry is the dominant uncertainty and the user chooses to establish it before refining appearance. This is an alternative to the standard appearance route, not a claim that every project must print a prototype.

1. Build the functional master from measurements and protected interfaces. If a physical test is needed, derive a small test piece from the same geometry and obtain the usual specific print approval. Record exactly what its fit, material, orientation and load checks establish.
2. Freeze the validated interface geometry and its source/hash. Keep untested properties explicitly unverified.
3. Offer and select a visual direction. Use a style card to record the intended character, a small set of required details, consistent surface/edge treatment and image proportions that cannot be copied because they conflict with function. Preserve the selected image and the user's style-card decision.
4. Apply the style to the same functional master, protecting its interfaces and paths. Compare protected geometry after edits; re-test any changed fit or load-bearing condition. A test-piece pass does not automatically validate the complete styled part.
5. Inspect actual front/right/top views, sections where needed and appearance against the card. Generated images are guidance, not dimensionally accurate molds. Confirm color, slice and inspect the physical result through the same final stages.

### Explicit concept-view waiver

Choosing function-first work does not silently bypass an existing design contract. For a schema-version-3 contract that omits intermediate concept three-view sets, record `view_set_waiver` with `status: confirmed`, `waived_stage: concept_three_view_sets`, the selected target's `primary_sha256`, and the user's actual `quote`, `source` and `occurred_at`. Record the mechanical source files and hashes. Never invent consent or infer it from a preferred workflow.

The waiver covers only the intermediate concept-view stage. Target identity, unresolved conflicts, mechanical evidence, actual model hash, accepted release review and real front/right/top renders remain required. Use `printlab design-check` to inspect the current contract; file checks do not independently prove visual or mechanical correctness.

## Adapting an existing model

Preserve the original, author, link, version, instructions and license. List protected mating surfaces, holes, tolerances, clips/rails and assembly/removal paths; identify editable exterior regions separately. Check protected regions and real interfaces after every revision. Do not lock the entire original appearance merely because its interface must remain unchanged. Recheck the original license before public sharing.

Use coherent design curves or surface controls for intended continuous forms; inspect the final exported geometry for unintended bulges, dents or abrupt curvature changes. Check deliberate seams, steps and asymmetric interfaces separately. Symmetry is a project decision, not a universal preference.

## Commands and records

Use `printlab design-check --help` for input, views and release checks. The template is `Templates/Project/Review/design-target.json`. Checking files, sources and hashes does not replace viewing the actual model. Record selection history with `printlab taste record`. Personal aesthetic preferences stay in local `Context/taste.md`; portable process lessons belong in `Context/lessons.md` with their scope and limits.
