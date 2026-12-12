from pathlib import Path
import zipfile
import pytest
from printlab import core, model_archive


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path / 'workspace')
    source = tmp_path / 'downloads'; source.mkdir()
    return source


def test_deduplicates_and_preserves_bundles_and_originals(downloads):
    (downloads / 'part.stl').write_bytes(b'synthetic original')
    (downloads / 'renamed.stl').write_bytes(b'synthetic original')
    with zipfile.ZipFile(downloads / 'assembly.zip', 'w') as archive:
        archive.writestr('part.step', 'model'); archive.writestr('texture.png', 'dependent image')
    (downloads / 'unrelated.txt').write_text('not a model')
    result = model_archive.archive_downloads(downloads)
    assert result['matched'] == 3 and result['added'] == 2 and result['unique'] == 2
    records = core.read_json(Path(result['index']))
    root = Path(result['index']).parent
    for sha, record in records.items():
        assert core.digest(root / record['file']) == sha
    assert len(list(downloads.iterdir())) == 4
    assert model_archive.archive_downloads(downloads)['added'] == 0


def test_archive_rejects_traversal_in_existing_index(downloads):
    target = core.ROOT / 'Library/References/DownloadedModels/index.json'
    core.write_json(target, {'a' * 64: {'file': '../../../escape.stl'}})
    with pytest.raises(core.WorkflowError, match='escapes'):
        model_archive.archive_downloads(downloads)


def test_does_not_follow_source_links(downloads, tmp_path):
    external = tmp_path / 'external'; external.mkdir()
    (external / 'private.stl').write_text('do not archive')
    try:
        (downloads / 'linked').symlink_to(external, target_is_directory=True)
        (downloads / 'part.stl').symlink_to(external / 'private.stl')
    except OSError:
        pytest.skip('Host does not permit symlink creation')
    result = model_archive.archive_downloads(downloads)
    assert result['matched'] == 0 and result['skipped_links'] == 2


def test_rejects_corrupt_existing_archive(downloads):
    (downloads / 'part.stl').write_bytes(b'original')
    result = model_archive.archive_downloads(downloads)
    record = next(iter(core.read_json(Path(result['index'])).values()))
    (Path(result['index']).parent / record['file']).write_bytes(b'corrupted')
    with pytest.raises(core.WorkflowError, match='checksum'):
        model_archive.archive_downloads(downloads)
