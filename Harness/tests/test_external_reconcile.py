"""External observations only read archives; no real printer calls."""
import copy
import contextlib
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from printlab import bambuddy, core


class ArchiveClient:
    def __init__(self, status='completed'):
        self.archive = {'id': 52, 'printer_id': 7, 'status': status}
        self.reads = []
        self.closed = False

    def get(self, path):
        self.reads.append(path)
        assert path == 'archives/52'
        return copy.deepcopy(self.archive)

    def post(self, *args, **kwargs):
        pytest.fail('Reconciliation must never upload or send')

    patch = post

    def close(self):
        self.closed = True


@pytest.fixture
def external(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {'bambuddy_url': 'http://localhost:8017'})
    core.new_project('External archive fixture')
    p = core.project_path('P001')
    jd = p / 'Print/Jexternal'
    job = {'id': 'Jexternal', 'project_id': 'P001', 'printer_id': 7, 'archive_id': 52,
           'revision': 'v001', 'state': 'printing', 'created_at': '2026-01-01T00:00:00+00:00',
           'bambuddy_url': 'http://localhost:8017', 'execution_origin': 'external_studio_observed'}
    core.write_json(jd / 'job.json', job)
    meta = core.read_json(p / 'project.json')
    meta.update(current_revision='v001', current_job_id='Jexternal', status='printing')
    core.write_json(p / 'project.json', meta)
    return p, jd, job


def reconcile(client):
    # Production CLI and periodic observers use this same lock as deletion.
    with core.lock('printer'):
        return bambuddy.reconcile('P001', 'Jexternal', client)


def test_completed_archive_preserves_evidence_and_requires_physical_review(external):
    p, jd, original = external
    client = ArchiveClient()
    result = reconcile(client)
    assert result['job']['state'] == 'awaiting_physical_review'
    assert result['terminal'] and not result['live_device_checked']
    assert core.read_json(p / 'project.json')['status'] == 'awaiting_physical_review'
    assert core.read_json(jd / 'job-before-archive-reconciliation.json') == original
    assert not (jd / 'dispatch.json').exists()
    first = next((jd / 'archive-observations').glob('*.json'))
    first_bytes = first.read_bytes()
    reconcile(client)
    assert first.read_bytes() == first_bytes
    assert len(list((jd / 'archive-observations').glob('*.json'))) == 2
    assert core.read_json(jd / 'job-before-archive-reconciliation.json') == original
    assert client.reads == ['archives/52', 'archives/52']


@pytest.mark.parametrize('endpoint', [None, '', 'http://different-service:8017'])
def test_missing_or_changed_endpoint_stops_before_network(external, endpoint):
    _, jd, job = external
    job['bambuddy_url'] = endpoint
    core.write_json(jd / 'job.json', job)
    client = ArchiveClient()
    with pytest.raises(core.WorkflowError, match='endpoint'):
        reconcile(client)
    assert not client.reads
    assert core.read_json(jd / 'job.json') == job


@pytest.mark.parametrize('field,value', [('id', 53), ('id', '52'), ('printer_id', 8), ('printer_id', True)])
def test_remote_identity_mismatch_never_changes_job(external, field, value):
    _, jd, job = external
    client = ArchiveClient()
    client.archive[field] = value
    with pytest.raises(core.WorkflowError, match='identity'):
        reconcile(client)
    assert core.read_json(jd / 'job.json') == job
    assert not (jd / 'archive-observation.json').exists()


@pytest.mark.parametrize('aid', [None, 0, -1, True, '52'])
def test_archive_requires_explicit_integer_id(external, aid):
    _, jd, job = external
    job['archive_id'] = aid
    core.write_json(jd / 'job.json', job)
    client = ArchiveClient()
    with pytest.raises(core.WorkflowError, match='archive ID'):
        reconcile(client)
    assert not client.reads


def test_unknown_status_preserves_active_state(external):
    _, jd, job = external
    result = reconcile(ArchiveClient('unexpected'))
    assert result['matched'] and not result['terminal']
    assert core.read_json(jd / 'job.json') == job
    assert core.read_json(jd / 'archive-observation.json')['archive_status'] == 'unexpected'


def test_old_external_job_cannot_complete_current_project(external):
    p, _, _ = external
    meta = core.read_json(p / 'project.json')
    meta.update(current_job_id='Jnewer', current_revision='v002', status='printing')
    core.write_json(p / 'project.json', meta)
    assert reconcile(ArchiveClient())['terminal']
    assert core.read_json(p / 'project.json') == meta


def test_periodic_observer_discovers_external_jobs_without_dispatch_receipt(external):
    client = ArchiveClient('failed')
    def factory(**kwargs):
        assert kwargs == {'write': False}
        return client
    results = bambuddy.reconcile_active_jobs(client_factory=factory)
    assert results == [{'project_id': 'P001', 'job_id': 'Jexternal', 'state': 'failed'}]
    assert client.closed
    assert core.read_json(external[0] / 'project.json')['status'] == 'needs_changes'


def test_observer_error_preserves_job_and_blocks_retry(external):
    client = ArchiveClient()
    client.archive['printer_id'] = 8
    result = bambuddy.reconcile_active_jobs(client_factory=lambda **kwargs: client)
    saved = core.read_json(external[1] / 'job.json')
    assert result[0]['state'] == 'unavailable'
    assert saved['state'] == 'printing'
    assert saved['reconciliation']['state'] == 'unavailable'


def test_dispatched_route_is_not_reinterpreted_as_external(external, monkeypatch):
    _, jd, _ = external
    core.write_json(jd / 'dispatch.json', {'transport': 'bambu_native'})
    from printlab import native
    expected = {'marker': 'native-specific-observer'}
    monkeypatch.setattr(native, 'reconcile', lambda *args: expected)
    client = ArchiveClient()
    assert reconcile(client) is expected
    assert not client.reads


def test_delete_waits_for_external_observation_and_does_not_recreate_project(external, monkeypatch):
    from printlab import project_delete
    fetching, deleting = threading.Event(), threading.Event()
    original_lock = core.lock

    @contextlib.contextmanager
    def observe_lock(name='workflow'):
        if name == 'printer' and threading.current_thread().name.startswith('deletion'):
            deleting.set()
        with original_lock(name):
            yield

    monkeypatch.setattr(core, 'lock', observe_lock)
    client = ArchiveClient()
    original_get = client.get

    def delayed_get(path):
        fetching.set()
        assert deleting.wait(3), 'Deletion did not reach the shared printer lock'
        return original_get(path)

    client.get = delayed_get
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix='observer') as observer:
        observed = observer.submit(bambuddy.reconcile_active_jobs, lambda **kwargs: client)
        assert fetching.wait(3)
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix='deletion') as deletion:
            deleted = deletion.submit(project_delete.delete, 'P001', 'P001')
            assert observed.result(timeout=5)[0]['state'] == 'awaiting_physical_review'
            assert deleted.result(timeout=5)['deleted'] is True
    assert not external[0].exists()
