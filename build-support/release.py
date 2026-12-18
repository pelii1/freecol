#!/usr/bin/env python3
"""Create a deterministic local archive; no upload, install or publishing."""
from datetime import datetime
import hashlib
from pathlib import Path
import sys
import zipfile


def stage_archive(stage, output, timestamp):
    output.mkdir(parents=True, exist_ok=True)
    archive = output / 'FreeCol.zip'
    checksums = output / 'SHA256SUMS'
    archive.unlink(missing_ok=True)
    checksums.unlink(missing_ok=True)
    for name in ['FreeCol.jar', 'FreeCol-metaserver.jar', 'LICENSE']:
        if not (stage / name).is_file():
            raise ValueError(f'Missing release input: {name}')
    for name in ['data', 'schema', 'jars']:
        if not any(p.is_file() for p in (stage / name).rglob('*')):
            raise ValueError(f'Empty release input: {name}')
    date = datetime.fromisoformat(timestamp.replace('Z', '+00:00')).timetuple()[:6]
    temporary = output / 'FreeCol.zip.tmp'
    try:
        with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            for path in sorted(stage.rglob('*')):
                if path.is_symlink():
                    raise ValueError(f'Unexpected release symlink: {path}')
                if path.is_file():
                    info = zipfile.ZipInfo('freecol/' + path.relative_to(stage).as_posix(), date)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o100644 << 16
                    z.writestr(info, path.read_bytes())
        temporary.replace(archive)
        checksums.write_text(hashlib.sha256(archive.read_bytes()).hexdigest() + '  FreeCol.zip\n')
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    stage_archive(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
