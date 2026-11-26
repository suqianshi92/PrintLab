import importlib.util
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location(
    'cad_public_links', Path(__file__).resolve().parents[2] / 'deploy/linux/cad_mcp.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_public_link_preserves_document_token_and_sentence_punctuation():
    original = {'id': 42, 'result': {'content': [{'type': 'text', 'text':
        'Open http://127.0.0.1:3245/model-id?token=1234567890.signature-_. ' }],
        'launch': {'browser': 'http://0.0.0.0:3245/model-id?token=1234567890.signature-_',
                   'engine': 'http://127.0.0.1:3245'}}}
    result = module.PublicLinks('https://cad.example.test/').rewrite(original)
    assert result['id'] == 42
    assert result['result']['content'][0]['text'] == (
        'Open https://cad.example.test/model-id?token=1234567890.signature-_. ')
    assert result['result']['launch'] == {
        'browser': 'https://cad.example.test/model-id?token=1234567890.signature-_',
        'engine': 'https://cad.example.test'}
    assert original['result']['launch']['engine'] == 'http://127.0.0.1:3245'


def test_only_this_engine_origin_is_rewritten():
    links = module.PublicLinks('http://192.0.2.10:3245')
    untouched = ['http://127.0.0.1:32450/model', 'http://localhost:8000/model',
                 'https://example.test/model', 'http://127.0.0.1:3245.evil.test/model',
                 'http://127.0.0.1:3245@evil.test/model', 'xhttp://127.0.0.1:3245/model']
    assert links.rewrite(untouched) == untouched
    assert links.rewrite({'domains': ['http://[::1]:3245']}) == {
        'domains': ['http://192.0.2.10:3245']}
    assert module.PublicLinks('').rewrite(untouched) == untouched


@pytest.mark.parametrize('origin', ['javascript:alert(1)', 'https://user:pass@example.test',
                                  'https://example.test/path', 'https://example.test/?token=secret',
                                  'https://example.test/#fragment', 'https://example.test:wrong',
                                  'https://example.test\n'])
def test_rejects_non_origin_or_credential_bearing_configuration(origin):
    with pytest.raises(ValueError):
        module.PublicLinks(origin)
