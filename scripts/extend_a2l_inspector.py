"""Build an attributed A2L-only extension beside the unmodified npm inspector.

Base: DMontgomery40/bambu-printer-mcp 1.1.33, GPL-2.0. Keep its licence and
sources. No upstream support claim: receipts name PrintLab's local extension.
Hardware ceilings: https://blog.bambulab.com/bambu-lab-a2l-creative-playground-extra-large/
Checked 2026-11-17: 330x320x325 mm, nozzle 300 C, bed 80 C, no chamber heater.
"""
import hashlib
import json
from pathlib import Path
import shutil
import sys

VERSION = 'printlab-a2l-2'
HASHES = {
    'dist/index.js': '18c531264cc791522cfae60d4766f8bae82b453233da6d4435be3350f3ac3306',
    'dist/safety/limits.js': '2a9f270643c7345eca6c7be204df3ceac1fc7fa74876443e51389b908df53364',
    'dist/safety/print-file.js': '2a531020ada2845215ef0c409622bf136c350a707133babe98e847f2a94c9e2e',
}


def extend(prefix):
    original = prefix / 'node_modules/bambu-printer-mcp'
    target = prefix / 'node_modules/bambu-printer-mcp-printlab-a2l'
    patches = {
        'dist/index.js': [('"a1", "a1mini", "h2d"', '"a1", "a1mini", "a2l", "h2d"')],
        'dist/safety/limits.js': [('export const MACHINE_LIMITS = {',
             'export const MACHINE_LIMITS = {\n    a2l: { nozzle: 300, bed: 80, chamber: 0, volume: [330, 320, 325] },')],
         'dist/safety/print-file.js': [
            # A2L wipe tower reheat has a trailing flag. Parse the original
            # numeric target and keep the upstream T/N and thermal checks.
            ("const args = parameters(argumentsText, 'A');",
             r"""const towerReheat = model === 'a2l' && code === 'M104' && /^T0\s+S\d+(?:\.\d+)?\s+N0\s+W$/.test(argumentsText);
                const args = parameters(towerReheat ? argumentsText.slice(0, -1).trim() : argumentsText, 'A');"""),
            ("const nozzleIndex = ['M104', 'M109'].includes(code) && dualNozzle;",
             "const nozzleIndex = towerReheat || (['M104', 'M109'].includes(code) && dualNozzle);"),
            ("['x2d', 'p2s'].includes(model)", "['x2d', 'p2s', 'a2l'].includes(model)"),
            ("['a1', 'a1mini'].includes(model)", "['a1', 'a1mini', 'a2l'].includes(model)"),
            ("if (!['M117', 'M118', 'M1002', 'M1006', 'M900', 'M970', 'M983.1', 'G383'].includes(code) && /[GM]\\s*\\d/i.test(argumentsText))",
             "if (!(model === 'a2l' && ((code === 'G390.7' && /^(M6\\s+G[46]\\s+C3|M[79]\\s+S1\\s+Z2\\.5)$/.test(argumentsText.trim())) || (code === 'M975' && /^S1\\s+R1\\s+M1$/.test(argumentsText.trim())))) && !['M117', 'M118', 'M1002', 'M1006', 'M900', 'M970', 'M983.1', 'G383'].includes(code) && /[GM]\\s*\\d/i.test(argumentsText))"),
        ],
    }
    output = {}
    for rel, replacements in patches.items():
        raw = (original / rel).read_bytes()
        if hashlib.sha256(raw).hexdigest() != HASHES[rel]:
            raise RuntimeError(f'Inspector upstream hash changed: {rel}')
        value = raw.decode()
        for before, after in replacements:
            if value.count(before) != 1:
                raise RuntimeError(f'Inspector patch anchor changed: {rel}')
            value = value.replace(before, after)
        output[rel] = value
    shutil.copytree(original, target, dirs_exist_ok=True)
    for rel, value in output.items():
        (target / rel).write_text(value)
    (target / 'PRINTLAB-EXTENSION.json').write_text(json.dumps({
        'version': VERSION, 'upstream': 'bambu-printer-mcp@1.1.33',
        'original_sha256': HASHES,
        'patched_sha256': {rel: hashlib.sha256(value.encode()).hexdigest() for rel, value in output.items()},
        'scope': 'A2L offline file inspection only; no printer operation',
    }, indent=2))


if __name__ == '__main__':
    extend(Path(sys.argv[1]))
