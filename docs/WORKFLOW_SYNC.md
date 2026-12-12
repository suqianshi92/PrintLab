# Shared workflows and local customization

PrintLab uses one shared workflow while keeping each installation's preferences, equipment and project evidence local. The common entry point is [the workflow skill](../Skills/printlab-workflow/SKILL.md); the full stages are in [Context/workflow.md](../Context/workflow.md).

## Shared improvements

- Three tracks cover functional CAD, appearance/remix and existing models without forcing concept selection onto dimension-only or unchanged imported parts.
- Appearance work can use two image selections or an explicitly recorded function-first/style-card alternative. Skipping intermediate concept views never skips actual-model release checks.
- External originals are archived by content hash; controlled geometry imports provide versioned checks and display assets. Preserve configured author projects separately: geometry imports do not preserve their color/material/modifier/slicer assignments.
- CLI and workbench use the same task approval and dispatch records. Route diagnosis, native/Studio/queue capability and external-task reconciliation retain machine-specific compatibility limits and uncertainty handling.
- The shared queue protections recheck the actual staged file, plate, options and material identity before starting. Project deletion retains external originals/shared history and protects active or uncertain work; importing workflow improvements must not remove these protections.

## What can be shared

[Portable lessons](../Context/lessons.md) explain checks that can help across printers: connector access, shared-source fit samples, support removal, bridge endpoints, tower stability, material quantity evidence and the difference between software success and physical acceptance. State conditions and limits. A report from one machine does not establish a universal temperature, clearance, speed, layer ratio or hardware capability.

Personal style choices and preferred models, real device cards, inventory, project files, photos, source evidence, chat records and credentials stay local. New installations start with the generic examples in `config/`; they do not inherit the maintainer's tastes or printer setup. A specific support product or a one-project geometry exception does not become a public default.

## Updating an existing workspace

Follow [UPGRADING.md](UPGRADING.md), preserve a verified backup and compare customized files before replacing code. Merge workflow changes into local notes instead of copying personal notes into the public repository. Retain project IDs, immutable revisions, approved packages and unresolved receipts. Mark old route descriptions as historical; current capabilities must come from the installed adapter and fresh checks.

The native workbench route targets X2D and depends on the separately installed, hash-locked helper/toolchain and supported device configuration. The public package does not bundle that native toolchain; missing dependencies block native sending, with Studio remaining a supported-combination fallback. Public source availability or passing offline tests does not prove that a user's printer has accepted a job. Studio automation also remains bounded by its supported operating system, version, language, model and feeding combination. Never switch routes after an uncertain send merely to try another tool.

The filename `x2d-final-review.md` remains for compatibility, but its general template now evaluates the actual machine and marks unavailable multi-nozzle/feeder features not applicable. Existing user preferences remain independent of this shared template.

## Model import setup and preview recovery

Geometry import is optional. Install the model dependencies into the CLI interpreter with `Runtime/venv/bin/python -m pip install -e './Harness[models]'` (Windows: `Runtime/venv/Scripts/python.exe`). Set `blender_path` in local Runtime/config.json to the installed Blender executable, following [CAD setup](CAD_SETUP.md). The regular workbench and archive command do not require these optional libraries.

New builds and imports mark previews as required. Slicing and prepared registration verify the GLB and cover against the build manifest. Historical unmarked builds retain their existing fingerprint rules; they are not silently rendered or migrated. Use `printlab preview PROJECT --repair --revision vNNN` to restore missing display assets explicitly. Recovery records derived display evidence separately and never rewrites the old build manifest. If a frozen manifest already binds a missing/corrupt preview, rebuild a new revision rather than changing approved inputs. Existence and hash checks do not establish visual correspondence or a tablet's successful rendering.
