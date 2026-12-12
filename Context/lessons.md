# Portable fabrication lessons

These practices can inform work on different printers. They are checks to apply to the actual geometry, material and machine, not universal print settings or proof of compatibility. Keep the originating measurements, images and private project records local. A single successful trial supports only its tested conditions; proposed changes remain candidates until checked.

## Geometry and assembly

- Compare concepts with views rendered from the actual model. Keep appearance targets, measured interfaces and inferred geometry distinct; a generated image is not an engineering drawing.
- Measure connector shells, rigid strain reliefs, flexible-cable bend space and insertion/removal paths separately. A slot sized only for the cable diameter may still prevent connection or removal. Use the actual cable assembly instead of a universal clearance value.
- Derive fit samples and the finished part from the same interface geometry. Record modeled clearance separately from print error. A short or stiff test carrier does not establish the full part's flexibility, retention or load capacity.
- After scaling, mirroring or conversion, verify units, axes, hole directions and protected interfaces. CAD millimeters and GLB meters require explicit scale handling; CAD/renderer up-axis conventions may also differ.
- Inspect actual overlap as well as contact distance. Matching bounding boxes or a zero minimum distance does not establish identical interfaces or absence of interference.

## Supports, bridges and surface quality

- Plan how supports will be removed before slicing enclosed slots, narrow cavities or hollow handles. Check tool access and removal paths; consider orientation, selective supports, part splitting or self-supporting geometry while preserving required interfaces.
- Inspect the layer toolpath before removing support beneath recessed holes or overhanging cavity roofs. Verify that bridges have supported endpoints and manageable spans. Orientation changes, supported roofs or deliberately removable sacrificial geometry are options to test, not automatic fixes.
- Where a slicer uses a purge/prime tower, inspect its footprint, height, bed adhesion, motion clearance and behavior with the actual materials. A tall or narrow tower may need a different layout or stabilization; dimensions and speeds must be established for the machine and job.
- Layer height, line width, nozzle, material, cooling and speed interact. Evaluate exposed curves and overhangs with the current manufacturer's profiles and a suitable sample. Do not transplant one part's numerical recipe or attribute a defect to one variable without evidence.
- Separate as-printed defects from damage introduced while removing support. Photographs and process comparisons may narrow hypotheses, but they do not automatically establish moisture, temperature or support removal as the cause.

## Materials and manufacturing decisions

- Identify whether remaining material comes from device telemetry, an inventory estimate or weighing. A reported 100% is not proof of a full spool; impossible upward jumps or conflicting consumption records require verification. Compare realistic usable supply with the whole job and a justified reserve before committing its color/material plan.
- Match the exact material/profile identity, not just a broad family label, especially for specialized support. Verify compatibility and the real feed path; no particular support product or nozzle assignment is a universal default.
- Compare orientation, part/plate splits, support, color changes and post-processing when optimizing total time. Include every plate, startup and purge cost; unknown human changeover time is not zero. Do not weaken agreed interfaces or quality simply to reduce the estimate.

## Execution and evidence

- Inspect the actual sliced startup, loading and heating sequence for the supported machine. Configuration labels, comments, progress counters and an acknowledgement do not prove extrusion. Check the real first layer separately.
- Preserve receipts for failed, cancelled or uncertain sends and reconcile the original task before retrying or changing routes. File creation, upload, device acceptance, extrusion, machine completion and physical acceptance are different results.
- A failed transport does not prove that every available transport or storage route is unsupported. Keep software capability, installation, live readiness and hardware validation separate.
- Read current shared context at each handoff and state what was actually checked. Retain the same project ID and freeze approved/issued packages; new source changes belong to a new revision.

## Adding a lesson

Record the conclusion, applicable geometry/material/nozzle/orientation, evidence type, uncertainty, counterexamples and validation still needed. Generalize the mechanism without publishing personal preferences, exact job histories or credentials. A lesson that depends on one printer or one numerical recipe stays a scoped local note until there is evidence for a broader claim.
