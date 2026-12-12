#!/usr/bin/env python3
"""Archive originals inside PRINTLAB_ROOT, retaining their download copies."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from printlab.model_archive import archive_downloads


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path.home() / 'Downloads',
                        help='Directory to scan; originals are never removed')
    args = parser.parse_args()
    print(json.dumps(archive_downloads(args.source), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
