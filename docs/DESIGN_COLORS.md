# Design colors

Select **设计配色** in a project's header. Click a part on the model or in the list, then choose a swatch. Use **单件** to inspect a small or hidden part and **原色** to compare with the original GLB. Changes are saved to the project. **存为方案** saves a named option. **确认配色** records a design decision. Subsequent edits keep the confirmed palette available separately.

## Share the design with an agent

The browser, CLI and MCP server open the same PrintLab workspace. There is no separate color database, model service, cloud account or printer requirement. The agent supplies creative suggestions through the tools. No model calls run automatically.

For a local MCP host, use the installed PrintLab CLI as the stdio command with arguments `colors`, `mcp`. Use the absolute path of the checkout that runs Studio. An example in the common JSON host format follows.

```json
{
  "mcpServers": {
    "printlab-colors": {
      "command": "/absolute/path/to/PrintLab/Harness/bin/printlab",
      "args": ["colors", "mcp"]
    }
  }
}
```

On Windows use the installed `Runtime\\venv\\Scripts\\python.exe` as the command and `["-m","printlab.cli","colors","mcp"]` as arguments. Set `PRINTLAB_ROOT` to the same workspace if the host supplies a different root. Confirm the expected project and revision with a read before any write. Without MCP, use the commands below with the Mac launcher or Windows PowerShell launcher.

| Tool | Parameters | Purpose |
| --- | --- | --- |
| `colors_projects` | none | Find project IDs and revisions. |
| `colors_get` | `project_id` | Read parts, palette, current draft, proposals, confirmed decision, previous design if applicable, history and token. |
| `colors_define` | `project_id, token, names` | Define unique part names before modeling, before any paint or proposal. |
| `colors_paint` | `project_id, token, assignments` | Apply a partial change to the current draft. A null value removes one override. |
| `colors_propose` | `project_id, token, name, assignments` | Add a named option without changing the current draft. Provide every intended part. |
| `colors_check` | `project_id, job_id` | Compare a saved slice with the confirmed color set without dispatch. |

Read before editing. Each successful edit returns the next token. On conflict, reread and preserve the other person's changes. Never retry a stale write automatically. Supply an optional short `note` to explain the intent. For example, after reading a model with a part ID of `n0`, use the current token in a proposal.

```bash
./Harness/bin/printlab colors projects
./Harness/bin/printlab colors get P001
./Harness/bin/printlab colors edit P001 --json '{"action":"propose","token":"CURRENT_TOKEN","name":"Midnight","assignments":{"n0":"#263443"},"note":"Dark shell to contrast with light lettering."}'
./Harness/bin/printlab colors check P001 JOB_ID
```

## From a concept to a physical model

1. Start with names that can also be exported as distinct mesh nodes. Ask about missing design constraints as needed. During concept design use the returned part IDs, such as `p0`. Prefer palette IDs over custom RGB. A named option can include different materials. Check their compatibility before manufacture.
2. After CAD, load a self-contained GLB with named nodes. Use the current scene's node IDs, such as `n0`. A single mesh can be recolored as one part. Surface painting, textures, an author's slicer configuration and tiny regions within a single mesh are outside this editor. GLB defaults to Y-up. A source using Z-up can set `model_up` to `z` in the project metadata.
3. Read `previous` after rebuilding. If every name matches uniquely, the user can carry prior colors into a new draft. Otherwise map the intended colors to the new parts in a proposal. Never infer identity from a prior node index. Reconfirm the result in the browser.
4. Read `confirmed.assignments` to prepare the separate, reviewed part-to-filament mapping in the manufacturing project. The editor writes only to `Review/colors.json`, keyed by revision and GLB digest. It never overwrites exports, rewrites an existing 3MF, changes a slot, or alters a job. A draft color choice does not automatically change a sliced file.
5. After producing a controlled slice, use `colors_check` to compare RGB sets on the selected plate. Review missing and extra colors, support material and any split plates. A match cannot detect swapped parts or distinct materials sharing an RGB. Inspect the actual sliced preview and verify fresh slot assignments. Printing still requires a separate, task-specific decision and the normal PrintLab checks.

Inventory colors with valid RGB come from Bambuddy. Only fresh matched assignments can supply a loaded label. A local chart in `Library/Materials/colors.json` may supply offline design swatches, for example `{"items":[{"id":1,"color_name":"Teal","material":"PLA","rgba":"158E87FF"}]}`. Charts are design references, never proof of installed spools. The browser groups identical product swatches for display. Individual inventory identities remain available to the agent. Without inventory or a chart, twelve reference colors are available. They do not represent actual stock. Custom colors use `#RRGGBB`. Screen color is approximate.
