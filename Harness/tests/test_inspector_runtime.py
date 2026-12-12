from pathlib import Path
import pytest
from printlab import core, inspection


def test_hash_bound_runtime_wins_over_launchd_path(tmp_path, monkeypatch):
    node=tmp_path/'node';node.write_text('synthetic executable');node.chmod(0o700)
    core.write_json(tmp_path/'native-toolchain.json',{'node':{'path':str(node),'sha256':core.digest(node)}})
    monkeypatch.setattr(inspection.shutil,'which',lambda _:pytest.fail('must not use broken PATH runtime'))
    assert inspection._find_node(tmp_path)==str(node)


@pytest.mark.parametrize('digest',['incorrect',None])
def test_changed_or_unbound_pinned_runtime_fails_closed(tmp_path, monkeypatch, digest):
    node=tmp_path/'node';node.write_text('synthetic executable');node.chmod(0o700)
    core.write_json(tmp_path/'native-toolchain.json',{'node':{'path':str(node),'sha256':digest}})
    monkeypatch.setattr(inspection.shutil,'which',lambda _:pytest.fail('must not hide changed pinned binary'))
    with pytest.raises(core.WorkflowError,match='binary changed'):inspection._find_node(tmp_path)


def test_no_pinned_runtime_keeps_portable_path_lookup(tmp_path, monkeypatch):
    monkeypatch.setattr(inspection.shutil,'which',lambda _:'/portable/node')
    assert inspection._find_node(tmp_path)=='/portable/node'


def test_missing_pinned_runtime_does_not_fall_back(tmp_path, monkeypatch):
    core.write_json(tmp_path/'native-toolchain.json', {'node': {'path': str(tmp_path/'missing'), 'sha256': 'missing'}})
    monkeypatch.setattr(inspection.shutil, 'which', lambda _: pytest.fail('must not fall back'))
    with pytest.raises(core.WorkflowError, match='unavailable'):
        inspection._find_node(tmp_path)
