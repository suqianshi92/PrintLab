# PrintLab · Agent workspace guide

PrintLab supports macOS, Windows and Docker-managed Linux deployments for Bambu Lab printers.

- Linux server deployments use `docs/LINUX_SERVER.md` and the deployment's Compose file. The source checkout includes `compose.linux.yaml` for reference. Keep `PRINTLAB_ROOT` separate from source. Follow the live workspace's local instructions for project work. Never run the desktop installer on the server.
- Desktop installations use this checkout as the workspace. Run `./Harness/bin/printlab` on macOS or `Harness/bin/printlab.ps1` on Windows. Preserve existing models, environments and configuration.

English is the primary language for maintained project instructions. Communicate in the user's preferred language; preserve original user statements, device UI labels and historical evidence. See `docs/LANGUAGE.md` for remaining Chinese content and migration boundaries.

## First desktop installation

Read `docs/AGENT_START.md` for setup, verification and role creation. Installation details are in `docs/SETUP.md`, third-party sources in `docs/DEPENDENCIES.md`, and device support in `docs/PRINTING.md`. Within the user's authorization, obtain third-party tools independently from their original authors and record versions and verification results. Setup downloads workbench dependencies from PyPI/npm.

## Design project handoffs

Use `Context/workflow.md` when working on a physical object. On takeover, use `printlab context PROJECT_ID` from the active workspace and summarize the version, confirmed choices, open questions and next action. Read additional files only for relevant gaps or changes. Record progress with `printlab handoff` when handing over the project. Source maintenance and operational queries alone need no design project or handoff.

## Roles and persistent records

Sarah handles devices, materials, faults and accessories. Mike maintains the workbench, tools and workflow. Each object has its own task group. Prompts are in `docs/ROLES.md`. Creating persistent chats or roles requires an explicit user request. Temporary delegation follows the current session's policy.

For authorized team setup, follow `docs/ONBOARDING.md`. Find existing chats before creating missing roles. Sara is Sarah's earlier name. Verify introductions and shared context by readback. Record any unsupported step as pending. Use `Context/team.md` for the team, `Context/onboarding.json` for progress and evidence, and `Review/team.md` for project assignments.

Append shared notes with `workspace note` and confirm devices with `workspace device`, supplying the current hash and rereading after conflicts. Register user-confirmed inventory through `material-intake` where Bambuddy writes are authorized. Before image generation, run `constraints capture PROJECT_ID` to preserve device, material and requirement sources. Before CAD or slicing, refresh changed context and update affected design records. Unknown facts remain unverified.

Keep preferences grounded in explicit user feedback. User data and credentials stay local. Review staged changes before committing source and exclude real device information, chats and personal records. Share general lessons only with applicable conditions and limits as described in `Context/lessons.md`.

## Design and printing

Follow the design tracks and [color protocol](docs/DESIGN_COLORS.md) in `Context/workflow.md`. The desktop skill is `Skills/printlab-workflow/SKILL.md`. Continue confirmed choices. Compare real geometry with the selected target. Check interfaces, tolerances, insertion paths, wall thickness and loads independently. Preserve editable sources and share interface parameters between test pieces and finished parts. Color confirmation never authorizes printing.

All tracks retain the project ID, immutable revision, source records, real GLB/cover previews and a controlled J-numbered slice. Geometry-only 3MF imports do not preserve an author's editable color, material or slicer configuration. For final manufacture, review quality, reliability, total print time, support-removal access, material changes and post-processing. Record actual slicing comparisons in the project's review using the source template `Templates/Project/Review/x2d-final-review.md`.

Printing approval binds the specific model version, sliced file, device, materials and current clear-plate evidence. Use the same task record through `printlab approve / submit / reconcile`. Installation, modeling, slicing and tests do not authorize printer operation. Inspect existing tasks before sending. For any uncertain upload, queue or send result, reconcile the same task before any retry or route change.

- Linux A2L with `PRINTLAB_STUDIO_EXTERNAL=1` follows the Linux section in `docs/EXTERNAL_SPOOL.md`. Keep Bambuddy read-only. Bind the reviewed Studio slice with `printlab studio-bind` before approval. The SSH agent executes `submit --execute` once. It clicks Send itself. Never add another click or switch to a queue.
- For other deployments, run `printlab dispatch-plan` before configuring permissions. Use the confirmed device, feeding route and user choices. Where permitted, evaluate Bambuddy first and recommend only necessary permissions. Explain LAN Only / Developer Mode effects on cloud features and let the user choose. If permission is declined, support is missing or preflight fails, follow `docs/PRINTING.md` and `Context/official-studio-dispatch.md` for supported Studio or manual handoff options.

After the device finishes, inspect the physical part. Record acceptance only after the user confirms fit, appearance, strength or actual use.

For desktop Studio errors `noWindowsAvailable`, `timeoutReached` or `Computer Use is not active`, read `docs/STUDIO_COMPUTER_USE.md`. Attempt at most one lightweight window-recovery round, with one action per call. Reuse a correct slice where supported. Record manual handoff separately from automatic dispatch.

With A2L manual feed, use the Studio palette and actual slice. Do not require a spool ledger or per-change registration. Minimize changes and waste even with AMS. See the manual feed section in `docs/EXTERNAL_SPOOL.md`.

For legacy single-nozzle Ext mode, check `printlab external-spool` and record a user-confirmed load only on actual loading or change. Keep planned purchases separate. Never use X2D final-send automation or an AMS queue for Ext. Only deployments explicitly configured and authorized for queue dispatch may use the external queue in `docs/EXTERNAL_SPOOL.md`.

## Third-party sources and publishing

Follow `docs/DEPENDENCIES.md`. Obtain third-party code, skills, weights, author models, applications and plugins independently from their original projects, retaining author attribution and licenses. PrintLab's noncommercial license covers only its original code and documentation. Publishing a model is a separate user request: check each model's sources and permissions.

## Existing apps and account synchronization

Before setup, record the Handy, Studio, Bambu Cloud and MakerWorld features the user already relies on. Preserve logins, network mode and existing credential scopes. Create a dedicated read credential for PrintLab. If the user needs cloud features, explain the specific effects of LAN Only / Developer Mode and confirm the chosen route. Use `docs/SYNC_TROUBLESHOOTING.md` to check history/collection sources, coverage dates and continued operation of existing apps. Importing old account history and MakerWorld account collections remains outside the current scope. Recover missing archive images with `printlab history-recover` as described in `docs/PREVIEW_RECOVERY.md`, recording sources and counts.
