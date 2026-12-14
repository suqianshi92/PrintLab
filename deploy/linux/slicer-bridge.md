# Bambu Studio slicing bridge

This private HTTP process runs inside the existing LinuxServer Bambu Studio
container. It launches the image's `/opt/bambustudio/AppRun` as `abc`, using a new
temporary HOME and `--datadir` for each operation. It never opens the desktop or
reads/writes the GUI's login configuration. There is no printer-send endpoint.

Mount these repository files read-only into the Bambu Studio container:

- `deploy/linux/slicer_bridge.py` → `/opt/printlab-slicer/slicer_bridge.py`
- `deploy/linux/slicer-service/run` → `/custom-services.d/printlab-slicer`
- The secret token file → the same absolute path used by the client.

The run script must be executable. This pinned LinuxServer image expects **flat
script files**, not service directories, in `/custom-services.d`. Its
`/docker-mods` bootstrap copies each file into an s6 service named
`custom-svc-<filename>`. Mounting a `printlab-slicer/run` directory is skipped with
`printlab-slicer: is not a file`. The custom service supervisor launches the
script; no host service or extra container is required. Keep Bambu Studio's
existing X11, CPU video encoding and `WEBKIT_DISABLE_COMPOSITING_MODE=0` settings.

Both containers mount `/data/printlab/workspace` and `/data/printlab/cache` at the
same absolute paths. The server accepts files only beneath workspace `Project`,
workspace `Library`, and `/data/printlab/cache/tmp`. Inputs must be regular files;
symlinks, parent traversal, arbitrary options and overwriting output files are
rejected. Set the workbench's `TMPDIR=/data/printlab/cache/tmp` so native project
export's temporary process profile is visible to the slicer.

Configure PrintLab:

```json
{
  "slicer_path": "/opt/printlab/deploy/linux/slicer-client",
  "slicer_profiles_path": "/data/printlab/workspace/Runtime/slicer-profiles"
}
```

The profiles directory is a read-only copy of
`/opt/bambustudio/resources/profiles` from the pinned image. Record the source
image digest when copying it. Refresh it only with an explicitly validated slicer
upgrade. Full resolved machine/process/filament profiles are copied into each
project's job directory by PrintLab before invoking the bridge.

Client environment:

```text
PRINTLAB_SLICER_URL=http://bambustudio:8790
PRINTLAB_SLICER_TOKEN_FILE=/data/printlab/workspace/Runtime/private/slicer.token
PRINTLAB_SLICER_ENGINE_SHA256=<sha256 of /opt/bambustudio/bin/bambu-studio>
TMPDIR=/data/printlab/cache/tmp
```

Generate the token as at least 32 random URL-safe characters; chmod the file
0600 for UID 1000. Mount only this token, not the workbench's other credentials,
into Bambu Studio. Port 8790 is internal only: do not publish it or proxy it
through NPM. `/health` has no secrets and is suitable for container health probes;
`/identity` requires the token and returns the engine and launcher hashes.

The server defaults to port 8790 and the paths above. Its optional environment
variables are `PRINTLAB_ROOT`, `PRINTLAB_SHARED_TMP`, `PRINTLAB_SLICER_TMP`
(default `/data/printlab/cache/slicer-run`), `PRINTLAB_SLICER_HOST`,
`PRINTLAB_SLICER_PORT`, and `PRINTLAB_SLICER_TOKEN_FILE`.

The client forwards CLI stdout/stderr and exit status. It verifies the pinned
engine hash on every call; the server refuses executable changes since startup.
PrintLab's existing `slicer_sha256` hashes the client launcher, not the engine:
keep the engine hash and image digest with deployment/verification records when
reviewing or reproducing a job. This transport does not weaken PrintLab's own
profile, artifact, lineage or print approval checks.

Only one operation runs at a time. A concurrent request gets a busy error without
starting another process. Slicing has an 840-second timeout (below PrintLab's
900 seconds); project export has 240 seconds (below PrintLab's 300 seconds).
Timed-out process groups are killed. Partial output is retained for inspection;
delete it only after checking the failed job before retrying. Connection failures
are never automatically retried. Large logs return their last 512 KiB per stream.

Run the isolated boundary tests (no printer or Bambu Studio required):

```sh
python3 -m unittest discover -s deploy/linux/tests -p 'test_slicer_bridge.py'
```

Deployment acceptance additionally requires real CLI help, a model information
query, a real slice from resolved official profiles, output archive inspection,
and checking that the desktop's logged-in UI still works. None of these sends a
print job.

For a Studio image upgrade, test the real embedded login form in an isolated
container without account/device credentials: enter synthetic phone/password
text, verify its rendered appearance, and clear it without submitting. Preserve
the production session and verify an ordinary embedded input there as well.
Access Selkies over HTTPS; current WebCodecs-based clients require a secure
context. New Selkies versions accept the existing `x264enc` setting as an alias
for `h264enc`; retain the CPU lock and WebKit/X11 settings unless separately
verified. Update the official profile snapshot and pinned engine hash together,
then repeat offline acceptance through the production bridge.
