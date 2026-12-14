# Linux Docker workbench

This fork adds a Linux server deployment while retaining the upstream macOS and
Windows commands. The workstation interface remains a remote agent chat and a web
browser. No Blender or KiCad desktop is required on either computer.

## Services and boundaries

The deployment uses one Compose project with three services:

| Service | Role | Browser access |
| --- | --- | --- |
| `printlab` | PrintLab Studio, Text-to-CAD, CAD and rendering runtimes | Studio on 8018, CAD Viewer on 3245 |
| `bambustudio` | Official Bambu Studio GUI and authenticated private slicing runner | Existing browser desktop |
| `bambuddy` | Printer, material and print-record API | Internal network only initially |

The application image is built with the root `Dockerfile`. It installs independent
upstream packages, retaining their licences: `cad-server`, `cad-mcp` and `cad`
0.11.9, CadQuery 2.6.1, and Blender's `bpy` 5.2.3. Text-to-CAD's KiCad integration
is installed as the `kicad` extra. CAD, CadQuery and Blender have separate Python
environments because their Python and OpenCASCADE versions differ. The workbench
dependencies and JavaScript packages use the upstream lock files.

`compose.linux.yaml` is the deployment template for this server layout. Review
its paths, UID/GID, existing `default_network`, pinned Studio image and private
`.env` before use. Production keeps a reviewed copy outside the source checkout.
Do not launch a second container with the existing `bambustudio` name; stop its
old Compose owner, preserve configuration and a rollback snapshot, then let the
unified Compose recreate it. The private slicer custom-service mount must be a
flat file at `/custom-services.d/printlab-slicer` for the pinned LinuxServer image.

`deploy/linux/blender` implements only the background Python and version options
used by PrintLab, using the official `bpy` wheel and an offscreen X server. It is
not a general replacement for the Blender desktop executable. Text-to-CAD can
also create its own Blender script environment when `cad run` needs it.

The container supervises Studio and the CAD daemon together. A stopped service
causes the container to exit; Compose's restart policy restarts both. SIGTERM
drains the CAD engine and stops Studio. CAD telemetry and automatic updates are
disabled; upgrade the pinned image and validate its exports instead.

## Files and persistence

The source is `/opt/printlab` inside the image. `PRINTLAB_ROOT` selects the separate
workspace; it does not change where templates, scripts or built frontend assets
are loaded from. Initialization copies missing guidance files without replacing
existing project records or user configuration.

The host deployment uses:

| Host path | Purpose |
| --- | --- |
| `/home/wt/code/PrintLab` | Fork source checkout, with `origin` and `upstream` |
| `/home/wt/docker/printlab` | Production Compose and deployment configuration |
| `/data/printlab/workspace` | Agent working directory and separate project Git repository |
| `/data/printlab/workspace/Runtime` | Runtime configuration, credentials and CAD state |
| `/data/printlab/cache` | Rebuildable CAD/uv caches and temporary slicing files |
| `/data/printlab/backups` | Optional manual backups on the same SSD; no scheduled backup |
| `/data/printlab/bambuddy/data` | Bambuddy database and archives |
| `/data/printlab/bambuddy/logs` | Rotated Bambuddy logs |
| `/data/printlab/bambustudio/config` | Existing Studio preferences and account state |

`workspace/Runtime` is a real directory on the same SSD as the workspace. It
contains private runtime state and is not served as a public project artifact.
After acceptance, obsolete PrintLab ZFS state, rollout copies and candidate images
were removed at the user's request. Keep one recent complete manual backup and
current verification evidence. No scheduled external backup is configured.

Run application work as UID/GID 1000, and preserve LinuxServer's PUID/
PGID startup mechanism for Studio rather than forcing its whole container to run
as a non-root user.

Additional Python interpreters requested by `cad run` are downloaded under
`/data/printlab/cache/python` (`UV_PYTHON_INSTALL_DIR`). The bundled CAD Python
remains read-only in `/opt/python`; do not make that image directory writable to
work around a missing integration interpreter.

Git records sources, parameters and written decisions. It is not a backup of all
images, binary models, uncommitted work or databases. Back those up separately;
SQLite state needs a consistent backup rather than an arbitrary live file copy.
Do not add runtime credentials, private tokens, caches or account data to Git.

## Network and agent integration

Use the existing private Docker network and reverse proxy. No application ports
need publishing to the host when the private proxy reaches containers directly:

- `printlab.home.wt` forwards to `printlab:8018`.
- `cad.home.wt` forwards to `printlab:3245`.
- `bambustudio.home.wt` keeps its existing Studio destination.
- Bambuddy is called through `http://bambuddy:8000`; no domain is needed initially.

The CAD Viewer retains upstream token authentication. Generate a viewer link with
`cad viewer --json`; for a remote browser replace only the local origin with the
configured HTTPS origin, preserving the path and token. Do not put bearer links
in logs or committed configuration. The reverse proxy must support the application's streaming
connections; direct browser viewing is independent of SSH port forwarding.

Codex runs on the SSH host and invokes the image's tools with `docker exec`.
For a remote browser, run the MCP transport through
`python /opt/printlab/deploy/linux/cad_mcp.py` with
`PRINTLAB_CAD_PUBLIC_URL=https://cad.home.wt`. This keeps the upstream `cad-mcp`
transport and sessions intact, replacing only this engine's loopback origin in
outbound JSON with its reachable origin. Document paths and bearer tokens are
unchanged. Local deployments without that variable use the original transport.
Do not allocate a TTY. It must share the container's CAD state and engine directory.
The PrintLab CLI is `/opt/printlab-venv/bin/printlab`, and Text-to-CAD is
`/opt/cad-venv/bin/cad`. The container needs neither SSH nor a Docker socket.
Point the remote project at `/data/printlab/workspace` so the agent reads shared
Context and Library guidance as well as individual projects.

The image initializes new configuration from `PRINTLAB_CAD_PYTHON`,
`PRINTLAB_STUDIO_URL`, `PRINTLAB_BAMBUDDY_URL`, and
`PRINTLAB_BAMBUDDY_PUBLIC_URL`. Existing configuration is intentionally preserved.
The production deployment must explicitly configure the slicing client path,
profile directory and credentials described alongside `deploy/linux/slicer*`.

## Existing Bambu Studio migration

Preserve its image digest, account volume, `/projects` data, GPU mapping, network
and browser URL. Preserve the known desktop fixes:

```yaml
PIXELFLUX_WAYLAND: "false"
SELKIES_USE_CPU: "true|locked"
SELKIES_ENCODER: x264enc
WEBKIT_DISABLE_COMPOSITING_MODE: "0"
```

Removing the last variable regresses embedded login-page painting because Bambu
Studio sets it to `1` by default. CLI slicing uses a separate data directory and
never edits the GUI account configuration. The old Compose owner must stop
managing the container before the new owner starts it; retain its configuration
for rollback until login input, model import and a real offline slice pass.

## Acceptance and limits

Validate each layer rather than treating an `Up` container as completion:

1. Both application health and CAD readiness; create and reopen a project.
2. A known-dimension parametric model, analytic volume, validity and STEP/STL
   exports; inspect the live viewer through the real browser origin.
3. A native PrintLab build with GLB and preview images, and a second immutable
   revision after editing parameters.
4. A KiCad file opens in the CAD Viewer; check ERC/DRC and fabrication exports
   separately when a real board is introduced. The bundled KiCad may save a
   nightly format; do not claim stable desktop compatibility.
5. Official Studio slicing with matching machine/process/filament profiles;
   inspect the sliced file and verify the chosen orientation and settings.
6. Recreate containers and verify persistence; restore a test backup.
7. Confirm remote chat attachments can be archived by the agent and associate
   physical-feedback photos with the correct model and slice revision.

No printer is required for project management, CAD or offline slicing. A future
printer's external-spool telemetry, dispatch and receipts require actual device
validation. Installation and smoke tests never send a print or invent physical
acceptance. The Windows desktop client's inline CAD view and attachment transfer
remain client-side acceptance steps even when server-side checks pass.

## A2L manual feeding

See [External feeding](EXTERNAL_SPOOL.md) for the manual palette, official
Studio flushing and changes, the optional legacy spool declaration, the
read-only Bambuddy status extension and the A2L file inspector. Use
`feeding_mode=manual` for hand-loaded dry boxes. Keep cloud access and
per-job approvals. The Studio path needs no printer-control credentials.

The host wrapper forwards `studio-bind`, `submit` and `studio-bridge send` to
`python3 /home/wt/code/PrintLab/deploy/linux/studio_host.py "$@"`. All other
commands use the regular CLI inside the PrintLab container. The host and both
containers share the same absolute workspace and cache paths and UID. Keep
the host helper and installed PrintLab package at the same revision.
