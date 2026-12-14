"""Optional MQTT monitoring for a cloud-connected printer; never forge send success."""
import json
import os


def enabled():
    return os.environ.get('PRINTLAB_BAMBUDDY_MONITOR_ONLY') == '1'


def allowed(topic, payload, request_topic, retain=False):
    if topic != request_topic or retain:
        return False
    try:
        data = json.loads(payload)
    except (TypeError, ValueError, UnicodeError):
        return False
    if not isinstance(data, dict) or len(data) != 1:
        return False
    group = next(iter(data))
    command = {'pushing': 'pushall', 'info': 'get_version'}.get(group)
    body = data[group]
    if not command or not isinstance(body, dict) or body.get('command') != command:
        return False
    if set(body) - {'command', 'sequence_id'}:
        return False
    sequence = body.get('sequence_id', '0')
    return type(sequence) in (str, int) and str(sequence).isdigit()


def install(client, request_topic):
    if not enabled():
        return
    from paho.mqtt.client import MQTTMessageInfo, MQTT_ERR_ACL_DENIED
    publish = client.publish

    def monitored_publish(topic, payload=None, qos=0, retain=False, properties=None):
        if allowed(topic, payload, request_topic, retain):
            # Forward the validated object, never ambiguous duplicate JSON keys.
            return publish(topic, json.dumps(json.loads(payload)), qos=qos,
                           retain=retain, properties=properties)
        result = MQTTMessageInfo(0)
        result.rc = MQTT_ERR_ACL_DENIED
        return result

    client.publish = monitored_publish
