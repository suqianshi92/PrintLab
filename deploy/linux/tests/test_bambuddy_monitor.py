"""Wire guard checks; run directly in the pinned Bambuddy image (no printer/network)."""
import importlib.util
import importlib.util as util
import asyncio
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'bambuddy/printlab_monitor.py'
spec = util.spec_from_file_location('monitor', SOURCE)
monitor = util.module_from_spec(spec)
spec.loader.exec_module(monitor)
TOPIC = 'device/SYNTHETIC/request'


class GuardTests(unittest.TestCase):
    def test_only_exact_status_and_version_queries(self):
        for value in [{'pushing': {'command': 'pushall'}},
                      {'info': {'command': 'get_version', 'sequence_id': '42'}}]:
            self.assertTrue(monitor.allowed(TOPIC, json.dumps(value), TOPIC))
            self.assertFalse(monitor.allowed(TOPIC, json.dumps(value), TOPIC, True))
            self.assertFalse(monitor.allowed('device/OTHER/request', json.dumps(value), TOPIC))

    def test_control_calibration_and_mixed_payloads_are_rejected(self):
        for command in ['ams_filament_setting', 'extrusion_cali_get', 'project_file',
                        'gcode_line', 'pause', 'resume', 'stop', 'ams_change_filament']:
            with self.subTest(command=command):
                self.assertFalse(monitor.allowed(TOPIC, json.dumps({'print': {'command': command}}), TOPIC))
        for value in [None, b'\xff', 'not-json', '[]', 'null', 'true',
                      json.dumps({'pushing': {'command': 'pushall'}, 'print': {'command': 'stop'}}),
                      json.dumps({'pushing': {'command': 'pushall', 'extra': 'unsafe'}}),
                      json.dumps({'info': {'command': 'get_version', 'sequence_id': None}})]:
            with self.subTest(value=value):
                self.assertFalse(monitor.allowed(TOPIC, value, TOPIC))

    @unittest.skipUnless(importlib.util.find_spec('paho') is not None, 'Paho is provided by the Bambuddy image')
    def test_blocked_commands_never_reach_transport_or_claim_success(self):
        class Client:
            def __init__(self): self.sent = []
            def publish(self, *args, **kwargs): self.sent.append((args, kwargs)); return 'sent'
        c = Client()
        with patch.dict(os.environ, {'PRINTLAB_BAMBUDDY_MONITOR_ONLY': '1'}):
            monitor.install(c, TOPIC)
        denied = c.publish(TOPIC, '{"print":{"command":"stop"}}', qos=1)
        self.assertEqual(denied.rc, 12)
        with self.assertRaises(RuntimeError): denied.wait_for_publish(timeout=.01)
        self.assertEqual(c.sent, [])
        self.assertEqual(c.publish(TOPIC, '{"pushing":{"command":"pushall"}}'), 'sent')
        self.assertEqual(len(c.sent), 1)

    def test_disabled_mode_preserves_upstream_behavior(self):
        class Client:
            def publish(self, *args, **kwargs): return 'original'
        c = Client(); original = c.publish
        with patch.dict(os.environ, {'PRINTLAB_BAMBUDDY_MONITOR_ONLY': '0'}):
            monitor.install(c, TOPIC)
        self.assertEqual(c.publish, original)

    @unittest.skipUnless(importlib.util.find_spec('backend') is not None, 'Run in the patched Bambuddy image')
    def test_actual_upstream_connect_hooks_only_issue_read_queries(self):
        from backend.app.services.bambu_mqtt import BambuMQTTClient
        import paho.mqtt.client as mqtt
        sent = []
        def capture(_client, topic, payload=None, **kwargs):
            sent.append(json.loads(payload))
            return mqtt.MQTTMessageInfo(1)
        with patch.dict(os.environ, {'PRINTLAB_BAMBUDDY_MONITOR_ONLY': '1'}), \
             patch.object(mqtt.Client, 'connect_async'), \
             patch.object(mqtt.Client, 'loop_start'), \
             patch.object(mqtt.Client, 'publish', capture):
            c = BambuMQTTClient('192.0.2.1', 'SYNTHETIC', 'unused', model='A2L')
            c.connect()
            self.assertFalse(c._request_topic_supported)
            c._on_connect(c._client, None, None, 0)
            c._probe_developer_mode()
            c._prime_kprofile_request()
            self.assertEqual(asyncio.run(c.get_kprofiles()), [])
            self.assertEqual(len(sent), 2)
            self.assertEqual({next(iter(x)) for x in sent}, {'pushing', 'info'})
            denied = c._client.publish(c.topic_publish, '{"print":{"command":"stop"}}')
            self.assertEqual(denied.rc, mqtt.MQTT_ERR_ACL_DENIED)
            self.assertEqual(len(sent), 2)


if __name__ == '__main__':
    unittest.main()
