"""Offline checks of label placement without any desktop or printer access."""
import hashlib
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('studio_dialog', Path(__file__).parents[1]/'studio_dialog.py')
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


def button(x=24, y=6, fill=b'abc', ink=b'xyz'):
    rows = [fill*80 for _ in range(32)]
    for i in range(18):
        rows[y+i] = fill*x + ink*(30-i) + fill*(80-x-30+i)
    return b''.join(rows)


@pytest.fixture
def reviewed(monkeypatch):
    monkeypatch.setattr(ui, 'SEND_BUTTONS', {hashlib.sha256(button()).hexdigest()})


@pytest.mark.parametrize('dx,dy', [(0, 0), (-4, 4), (2, -3), (4, 4)])
def test_label_displacement(reviewed, dx, dy):
    assert ui.send_button_matches(button(24+dx, 6+dy))


@pytest.mark.parametrize('rgb', [
    button(29), button(y=1), button(fill=b'eee'), button(ink=b'xyy'),
    button()[:-3], b'xyz'+button()[3:], b'abc'*2560,
])
def test_unrecognized_or_damaged_controls(reviewed, rgb):
    assert not ui.send_button_matches(rgb)


def test_manual_option_needs_check_mark(monkeypatch):
    off = b'abc'*(18*18)
    monkeypatch.setattr(ui, 'OFF', hashlib.sha256(off).hexdigest())
    assert ui.manual_checkbox(off) is False
    green = b'\x00\xc8\x60'
    with pytest.raises(ValueError):
        ui.manual_checkbox(green*(18*18))
    tick = {(4,8),(6,10),(8,11),(11,10),(13,7),(14,6)}
    on = b''.join(b'\xff'*3 if (x,y) in tick else green for y in range(18) for x in range(18))
    assert ui.manual_checkbox(on) is True
    with pytest.raises(ValueError):
        ui.manual_checkbox(on[:-3])


def test_ext_binds_entire_tile_and_rejects_changed_label(monkeypatch):
    monkeypatch.setattr(ui,'EXT',hashlib.sha256(b'abc'*(57*23)).hexdigest())
    tile = b'abc'*(67*52)
    assert ui.ext_tile(tile) != ui.ext_tile(b'xyz'+tile[3:])
    with pytest.raises(ValueError):
        ui.ext_tile(b'xyz'*(67*52))


def test_legacy_single_proof_only():
    old = dict(slot='reviewed',weight='2.45 g')
    assert ui.matches_dialog(dict(slot='reviewed',manual_multi=False,ext_count=1),old)
    assert not ui.matches_dialog(dict(slot='reviewed',manual_multi=True,ext_count=1),old)
    assert not ui.matches_dialog(dict(slot='reviewed',manual_multi=False,ext_count=2),old)
