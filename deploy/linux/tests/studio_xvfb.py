"""Run only in an isolated, offline disposable Studio image under xvfb-run."""
import datetime as dt
import os
from pathlib import Path
import json
import subprocess
import tempfile
import sys
import time

import gi
gi.require_version('Gtk','3.0')
from gi.repository import Gtk
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio_dialog as ui

if os.environ.get('DISPLAY') != ':99' or Path('/data/printlab/workspace').exists():
    raise SystemExit('Run in a disposable Xvfb container without workspace mounts')
wm = subprocess.Popen(['openbox'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
clicks = []


def pump():
    for _ in range(20):
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(.01)


try:
    pump()
    win = Gtk.Window(title='Isolated dummy button')
    button = Gtk.Button(label='Dummy')
    button.set_size_request(80, 32)
    button.connect('clicked', lambda *_: clicks.append(True))
    win.add(button)
    win.show_all()
    win.present()
    pump()
    window = str(win.get_window().get_xid())
    origin = win.get_window().get_origin()[1:]
    with tempfile.TemporaryDirectory() as tmp:
        ui.ROOT = Path(tmp)
        jd = ui.ROOT/'P001-test/Print/Jtest'
        jd.mkdir(parents=True)
        proof = dict(window=window, gcode_sha256='dummy')
        ui.snapshot = lambda: (proof, None, origin)
        common = dict(job_id='Jtest', fingerprint='dummy')
        receipt = dict(**common, transport='bambu_studio', state='awaiting_ui_send', command_sent=False,
                       artifact_sha256='dummy', send_deadline=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=10)).isoformat())
        approval = dict(**common, plate_clear=True, confirmation_event_id='dummy')
        job = dict(id='Jtest', state='dispatching', artifact_sha256='dummy',
                   mapping=dict(transport='bambu_studio', use_ams=False, studio_dialog=proof))
        for name, data in [('job',job), ('approval',approval), ('dispatch',receipt)]:
            (jd/(name+'.json')).write_text(json.dumps(data))
        request = dict(action='click', pid='P001', jid='Jtest', directory=str(jd), fingerprint='dummy')
        ui.run(dict(action='check'))
        pump()
        assert not clicks
        try:
            ui.run({**request, 'fingerprint':'changed'})
            raise AssertionError('wrong fingerprint accepted')
        except ValueError:
            pass
        assert ui.run(request)['clicked_send_once']
        pump()
        try:
            ui.run(request)
            raise AssertionError('duplicate accepted')
        except FileExistsError:
            pass
        pump()
        assert clicks == [True], clicks
        print('Isolated GTK received exactly one click. Check, changed fingerprint and duplicate received none.')
finally:
    wm.terminate()
    wm.wait(timeout=3)
