"""Offline recognition of the translated wx plate label on the send dialog."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('studio_dialog', Path(__file__).parents[1]/'studio_dialog.py')
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


@pytest.mark.parametrize('label', ['增稳低温打印板', '增稳低温...', '增稳低…', '增稳...'])
def test_supertack(label):
    assert ui.dialog_bed(['测试工程', label, '耗材丝']) == 'Supertack Plate'


def test_pei():
    assert ui.dialog_bed(['纹理PEI...']) == 'Textured PEI Plate'


@pytest.mark.parametrize('labels', [[], ['低温打印板'], ['增...'], ['纹理PEI...', '增稳低...'], ['增稳低温错误']])
def test_unknown_or_ambiguous_labels_block(labels):
    with pytest.raises(ValueError):
        ui.dialog_bed(labels)
