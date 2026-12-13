# Single-nozzle external feeding

The Bambuddy queue adapter supports an explicitly selected external single spool
on A1, A1 mini, A2L, P1S and X1 Carbon. Existing AMS jobs retain their original
checks and mappings. Software support is not evidence of a physical print.

## Linux A2L via the official Studio desktop

With `PRINTLAB_STUDIO_EXTERNAL=1`, use the SSH host CLI for this route. Keep
Bambuddy read-only and preserve the cloud connection. The web workbench can
show the project and job. Only the SSH agent runs the final action.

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
   reserves the print, clicks once in Studio and checks device reports.
   Never ask for another click. A click alone proves no device acceptance.
   A missing response or unmatched name requires read-only reconciliation.
   Never send again, change transports, or erase an uncertain receipt.

The supported UI is LinuxServer Studio 2.9.2.62, dark Chinese UI, 100% scale,
A2L 0.4 mm, Textured PEI Plate or Supertack Plate, a single Ext material, no AMS.
Use `workspace device` to update `user_confirmed.build_plate_description` when
changing the physical plate. The editable project export and dialog binding
default to this field. For `slice`, specify `--bed-type 'Supertack Plate'` for
the Chinese 增稳低温打印板 (Cool Plate SuperTack), or `--bed-type 'Textured PEI Plate'`
for textured PEI. Omission keeps a slice trial-only. The saved project, UI, job
and actual G-code must agree. Changing plates requires a compatible re-slice
and its own approval. Use the filament preset's SuperTack temperatures.

A changed UI,
ambiguous cached toolpath, hidden control or changed task stops automation.
Revalidate the controls after upgrades. The helper uses the existing desktop
via one-shot host Docker exec calls. It exposes no network endpoint and passes
no Docker socket to either container. The authenticated slicing service stays
separate from dispatch. Simulated click tests use an offline disposable
container with Xvfb, no production workspace and a dummy button.

## Setup and normal interaction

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
and the existing A1-family bounded `M109 H` wait form. Other forms remain rejected.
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
