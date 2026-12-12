---
name: printlab-workflow
description: Use PrintLab's shared project, version, preview, slicing and approval records for functional parts, appearance-led design/remix and existing downloaded models.
---

# PrintLab workflow

Use the current checkout as the workspace. Read its `AGENTS.md`, `Context/workflow.md`, local user/device context and the target project's `latest_session` handoff. Check the current CLI `--help`; use `Harness/bin/printlab` on Mac or `Harness/bin/printlab.ps1` on Windows. Continue an existing project and its confirmed choices rather than creating another copy.

## Select a track

- **A — Functional CAD:** confirm measurements, interfaces, assembly paths and acceptance criteria; model the functional geometry directly and show actual views/dimensions. No AI concept selection is required.
- **B — Appearance/remix:** follow `Context/image-to-print.md`, preserving the selected appearance and protected mechanical geometry. Its optional function-first/style-card route requires an explicit, recorded concept-view waiver when an existing design contract would otherwise require those views. Actual-model review remains mandatory.
- **C — Existing model:** archive with `printlab archive-models --source DIRECTORY`, preserving the original, author/source/license information and multi-file bundles. Import/register a controlled revision, check actual dimensions and machine/material compatibility, then slice. Do not replace a configured author 3MF with a geometry-only import when its assignments or settings must be retained.

Use the available modeling tools and user-selected model; do not install a fixed agent-model preference for every user.

## Shared output and review

All tracks use a stable project ID, immutable design revision, actual `Exports/vNNN/model.glb` and `Preview/vNNN/cover.png`, and a J-numbered slice created by `printlab slice`. Preserve original sources and distinguish geometry-only, editable slicer and sliced 3MF files. Check preview content and orientation; file presence does not establish visual accuracy or physical fit.

Complete the final manufacturing review, including support-removal access, material identity/supply, print-time alternatives and uncertain physical properties. Register a prepared task when it will be printed later. Preparation never grants permission to send.

## Dispatch and feedback

Use the selected supported adapter and the shared `approve / submit / reconcile` records. Diagnose compatibility first; preserve file/device/material binding, current plate-clear evidence and single-send guards. Reconcile an uncertain outcome before retrying or changing adapters. Never operate a printer merely to install or test the workflow.

Separate device acceptance, extrusion, first layer, completion and physical acceptance. Record a handoff and source-linked feedback. General lessons with cross-printer reasoning may enter `Context/lessons.md`; personal taste, device credentials, specific recipes and project records remain local.
