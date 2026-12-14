# Single-nozzle external feeding

The Bambuddy queue adapter supports an explicitly selected external single spool
on A1, A1 mini, A2L, P1S and X1 Carbon. Existing AMS jobs retain their original
checks and mappings. Software support is not evidence of a physical print.

## Linux A2L via the official Studio desktop

With `PRINTLAB_STUDIO_EXTERNAL=1`, use the SSH host CLI for this route. Keep
Bambuddy read-only and preserve the cloud connection. The web workbench can
show the project and job. Only the SSH agent runs the final action.

### Manual feed and project colours

Use `workspace device` with the device document SHA to set
`user_confirmed.feeding_mode` to `manual` for the Linux A2L. The user
feeds one nozzle by hand. Dry boxes can be added or removed independently.
Do not assign them slot IDs, ask for spool registration, or edit an old
`loaded-external.json` to prepare a manual job. `printlab materials` reads
the optional local palette. `printlab materials --ledger` reads the separate
Bambuddy ledger only on request.

For new editable projects, pass `--color '#000000' --standby` to
`printlab export-project` with a resolved filament preset. The first colour
is the default for a single solid. Standby appends matching swatches from
`Library/Materials/studio-palette.json` without assigning them to geometry.
Example file for a PETG Matte preset

```json
{"colors":[{"profile_id":"GFG03","material":"PETG Matte","name":"白色","color":"#FFFFFF"}]}
```

Repeat `--color` in assignment order. For different presets pass matching
`--filament` entries without standby. Studio can also edit the palette.
Use the installed Studio limits per project. A swatch makes no claim about
physical supply. Preserve assignments on multipart models.

For every multicolour design, including AMS, prefer fewer changes and less
waste. Compare orientation, colour bands, inlays or separately printed parts.
Compare sliced change count, total grams, flushed material and time when
available. Keep fit, strength and visible quality in the decision. Avoid
arbitrary caps and do not zero flushing to improve an estimate.

For actual manual changes, assign Studio filaments and use native filament
changes or part colours. Recalculate the directional flushing matrix in
Studio after colour changes, inspect it and save before slicing. Map all used
colours to Ext and enable 外挂料多色打印 only for multiple used filaments.
Review the start colour, changes, layers and per-colour grams from the G-code.
Matrix entries are reference volumes before multipliers. They are separate
from actual waste. An ordinary pause is listed separately and does not
generate a flushing plan. Follow the printer prompts for physical changes.
Allow extra time for manual intervention.

The printer's Ext colour, preset and unknown remaining quantity are advisory.
If the reported material family conflicts with the starting material, record
the user's actual confirmation of `material_loaded` for this specific task.
Use the same event when the user also confirms printing and plate clearance.
A definite empty feed still needs attention. Never modify the printer or
Bambuddy inventory to make a status match.

### Register and send

1. Review the current verified revision and check for unresolved prints. Save
   the official single-plate project as `Print/REV/PID-REV-unique-name.3mf`.
   Open this saved file in Studio, slice, inspect the result, and leave the
   final send dialog in the foreground. Use a new task name for a reprint.
2. The agent runs the following before asking for print approval. Use the
   actual project, revision and verified physical bed. Add `--check-only`
   to test without registering a job. The default registers a J-numbered job
   containing the exact session G-code and a copy of the source project.
   A normal headless slice cannot authorize an unrelated GUI slice.

   ```sh
   printlab studio-bind "$PID" --file "Print/$REV/$PID-$REV-$NAME.3mf"
   printlab confirmation "$PID" "$JID"
   ```

3. Use the returned job ID. Collect only missing facts in chat. Preserve each
   actual quote, source and original time. For a single message confirming both
   this print and the clear plate, the agent runs the following. If the facts
   came separately, record each fact separately and use the last event ID.

   ```sh
   printlab record-confirmation "$PID" "$JID" --facts-json '{"print_authorized":true,"plate_clear":true}' \
     --quote "$USER_QUOTE" --source "$SOURCE" --confirmed-at "$ISO_TIME"
   printlab approve "$PID" "$JID" --confirmation-event "$EVENT_ID"
   printlab submit "$PID" "$JID" --execute
   printlab reconcile "$PID" "$JID"
   ```

4. Plain `submit` performs preflight. With `--execute`, the same command
   reserves the print and clicks once in Studio. The SSH CLI checks for a fresh
   report matching this task immediately and every two seconds for up to 60
   seconds. It returns as soon as the printer accepts the task. Allow time for
   preflight and the final network request when setting a command timeout.
   Never ask for another click. A click alone proves no device acceptance.
   A missing response or unmatched name requires read-only reconciliation.
   Never send again, change transports, or erase an uncertain receipt.

The supported UI is LinuxServer Studio 2.9.2.62, dark Chinese UI, 100% scale,
A2L 0.4 mm, Textured PEI Plate or Supertack Plate, one external feed, no AMS.
Use `workspace device` to update `user_confirmed.build_plate_description` when
changing the physical plate. The editable project export and dialog binding
default to this field. For `slice`, specify `--bed-type 'Supertack Plate'` for
the Chinese 增稳低温打印板 (Cool Plate SuperTack), or `--bed-type 'Textured PEI Plate'`
for textured PEI. Omission keeps a slice trial-only. The saved project, UI, job
and actual G-code must agree. Changing plates requires a compatible re-slice
and its own approval. Use the filament preset's SuperTack temperatures.

Use the exact estimates reported by `studio-bind`. Studio rounds its visible
counters. Differences up to one minute or one gram do not change the job or
require a new slice or approval. A larger discrepancy warrants checking the
selected task. The source project, G-code hashes and actual send options
remain binding. A normal bind already runs the checks. Reserve `--check-only`
and non-executing `submit` for diagnostics.

For stale idle or finished reports, the SSH route requests one status update
with the Bambuddy read credential. It still requires a fresh device report
before sending. No queue write, plate acknowledgement or resend is involved.

The send button accepts the reviewed 80 × 32 renderings with up to four
pixels of text displacement. The label and border must still match. Unknown
controls, ambiguous toolpaths, occlusion or a changed task stop automation.
Revalidate the controls after upgrades. The helper uses the existing desktop
via one-shot host Docker exec calls. It exposes no network endpoint and passes
no Docker socket to either container. The authenticated slicing service stays
separate from dispatch. Simulated click tests use an offline disposable
container with Xvfb, no production workspace and a dummy button.

## Legacy single-spool mode and external queue

After selecting the **actual** printer, use `workspace device` with the current
document SHA to record `user_confirmed.feeding_mode: "external"`. A planned
purchase must not become a connected/owned device or a loaded spool.

When the user confirms loading or changing a spool, read `printlab external-spool`
and use its SHA to record the new load:

```sh
printlab external-spool --file /path/to/confirmed-load.json \
  --source 'User statement and conversation reference' --expect-sha missing
```

The JSON contains `loaded: true`, `name`, the material family in `material`,
eight-digit RGBA `color`, and the installed filament preset's `profile_id`.
An optional `inventory_id` must identify a matching, unarchived Bambuddy spool.
Resolve preset IDs from the installed official profiles; never invent a product
SKU or silently substitute a similarly named material. The assistant prepares
the JSON; users do not need to edit files or provide firmware slot numbers.

Use `loaded: false` and the current SHA when the user unloads the spool. This
command writes only the local declaration, not printer configuration or inventory.
If the printer still reports a different material/preset, explain the conflict
and correct the actual external-spool setting before printing. Never overwrite a
conflicting report with the declaration.

`slice` without an explicit mapping inherits the current external load when the
device default is external. The filament profile and color passed to slicing
must match the declaration. The generated mapping binds the declaration SHA,
printer, single external feed 254, physical nozzle 0, and `use_ams: false`.
Changing/unloading/reconfirming the spool invalidates earlier task fingerprints.
Prepare the job again with the current load; do not silently refresh an approval.

Normal conversation is: “I loaded white PETG” once on change, followed by normal
design/slicing and an exact-job print confirmation. The web view displays a
**user-confirmed external spool**, separately from device telemetry and inventory.
The final checkbox confirms material suitability/quantity and a clear plate.
Unknown quantity is an explicit warning, not an invented full spool or an AMS
percentage requirement. Current scope does not automatically estimate or debit
external spool weight. A normal dry box supplies no humidity or weight telemetry.

Only one project filament is supported on this route. Multi-material objects or
separate support materials require a revised single-material design or split
plates. Automatic paused/manual color-change workflows are not enabled here.

## State and dispatch guarantees

- Model/file/profile/nozzle/plate checks remain active. An unknown printer is not
  treated as an A1; A2L keeps its own identity and official profiles.
- A local load confirmation never synthesizes connection state, sensor presence,
  a timestamp or material remaining. Explicit device conflicts block dispatch.
- Queue upload, queue readback and start all bind the chosen feeding mode. A
  changed remote `use_ams` or external feed prevents start.
- Load changes use the same printer lock as dispatch. Device reports are read
  again after upload, and ambiguous send results retain their receipts for
  reconciliation. There is no automatic retry or transport switch.

## Small, pinned dependency extensions

`deploy/linux/bambuddy` derives from the existing pinned image. It adds
`last_print_update` to the status schema and response, advancing it only after
processing an inbound print-status report containing `gcode_state`. HTTP polling
and command acknowledgments do not refresh it. No permissions, database schema,
network mode or printer-control behavior change. An absent field retains legacy
AMS timestamp handling; an explicitly zero/stale/invalid new field fails closed.
The Docker build refuses changed upstream patch anchors.

The original `bambu-printer-mcp@1.1.33` remains unmodified for existing models.
`scripts/extend_a2l_inspector.py` creates an attributed GPL-2.0 sibling used only
for A2L file inspection, with pinned source hashes and a receipt extension marker.
It adds the model and its independent thermal limits, and recognizes bounded
vendor forms present in the installed official A2L startup/printing G-code:
`G390.7 M6 G4/G6 C3`, `G390.7 M7/M9 S1 Z2.5`, `M975 S1 R1 M1`, `SYNC R0 T…`,
the A2L wipe tower reheat flag in `M104 T0 S… N0 W` and the existing A1-family bounded `M109 H` wait form. Other forms remain rejected.
The official startup-template comparison remains a separate required check.
This is a local extension, not a claim of upstream A2L certification. These
checks do not constitute complete motion/collision simulation.

Hardware source: [Bambu Lab's A2L specification](https://blog.bambulab.com/bambu-lab-a2l-creative-playground-extra-large/)
(checked 2026-11-17): 330 × 320 × 325 mm, 300 °C nozzle, 80 °C bed, no active
chamber heater. Editable profiles cannot raise the thermal limits.

Before changing dependency versions, review patch hashes/anchors, run the real
inspector negative tests, existing AMS regression suite and official A2L offline
slices. On the actual printer, verify external-feed IDs, fresh idle status,
installed nozzle, storage, network/control permissions, first send and first
layer. No printer is required for the simulated queue tests; those tests are
never recorded as physical acceptance.

## Cloud-connected monitoring

The Linux Compose enables `PRINTLAB_BAMBUDDY_MONITOR_ONLY=1` in the derived
Bambuddy image. It permits MQTT status (`pushing.pushall`) and firmware-version
(`info.get_version`) queries only. Other outgoing MQTT payloads are rejected
locally with an error code; no successful send receipt is fabricated. Automatic
K-profile requests, developer-mode probes and request-topic subscriptions are
suppressed. This avoids command-verification warnings observed on a cloud-mode
A2L while preserving its Handy/cloud connection. PrintLab retains its read-only
API key; automatic archiving is initially disabled.

This is an opt-in, pinned-image guard, not an upstream Bambuddy feature. Patch
anchors fail closed on source changes. To enable future Bambuddy control, first
revisit the user's network-mode choice and validate the physical route, then
explicitly disable this guard and grant scoped credentials. Official Studio
remains the sending route while the user keeps cloud mode. Do not clear firmware
warnings or change printer settings merely to complete onboarding.
