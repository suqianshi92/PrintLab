# Official Bambu Studio dispatch

Read `docs/PRINTING.md` and verify the actual operating system, Studio version/language, printer, materials and helper support. Do not use an old successful configuration as evidence for a changed installation.

## Diagnose before controlling windows

Run `printlab studio-bridge diagnose --project PROJECT --job JOB` for an offline compatibility check. It does not open Studio, connect to the printer, approve or send. A static match does not establish system permission or current device readiness. Existing receipts, send claims or holds must be resolved before another send.

The workbench and `printlab studio-bridge send --project PROJECT --job JOB` share the same helper. Without `--execute`, the CLI diagnoses only. With `--execute`, it uses the existing specific approval, fresh preflight, file binding and one-shot reservation. **Do not separately reserve the task before calling this helper**, because the helper owns that sequence. The helper still needs a supported graphical desktop and the user's system permissions; it is not a headless native network transport.

## Supported helper or manual UI fallback

1. Read the project's handoff, current revision, existing dispatch receipts and live device state. Reconcile an unresolved task first.
2. Confirm that the model/slice/materials match the user's specific print request and record current plate-clear evidence with its actual time.
3. Where needed, use `printlab studio-copy --help` to prepare an official-app package from an unsent job. Preserve the file comparison and task association.
4. Bind `printlab approve` to the exact package, device and materials. Do not refresh an old confirmation's timestamp merely by recording it again.
5. Use the supported helper entry above. If the helper cannot handle the current combination, inspect the bounded fallback in `docs/STUDIO_COMPUTER_USE.md` instead of pretending helper support exists.
6. For the separately controlled official UI path only: open the exact uniquely named sliced package, verify its preview, printer, plate, nozzles and feed mapping; run `printlab submit` preflight and then `submit --execute` to reserve one UI send. Click once within the returned window and reconcile the same task. This reservation workflow is an alternative to the helper, not a preliminary step for it.
7. Use `printlab reconcile` to read back the matching task. Verify extrusion and the first layer separately. If a timeout or uncertain outcome occurs, inspect the original task and device; do not send through another route.
8. Record physical feedback after completion. Remove the part and clear the plate before another job.

Each installation must build and explicitly authorize its own macOS helper where supported. Unsupported Studio versions, feeding combinations or operating systems remain unsupported even if an offline diagnosis or source-code test passes. A native X2D route uses a different, independently installed locked toolchain; it does not expand this helper's compatibility.
