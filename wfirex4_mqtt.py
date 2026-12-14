#!/usr/bin/env python3
"""Poll an RS-WFIREX4 sensor and publish readings over MQTT 3.1.1."""

import argparse
import json
import os
import signal
import socket
import ssl
import sys
import struct
import time
from datetime import datetime, timezone


SENSOR_REQUEST = bytes.fromhex("aa00011850")
STOP = False


def mqtt_string(value):
    encoded = value.encode("utf-8")
    return struct.pack("!H", len(encoded)) + encoded


def mqtt_length(value):
    result = bytearray()
    while True:
        digit = value % 128
        value //= 128
        result.append(digit | (0x80 if value else 0))
        if not value:
            return bytes(result)


def read_exact(connection, length):
    data = bytearray()
    while len(data) < length:
        chunk = connection.recv(length - len(data))
        if not chunk:
            raise ConnectionError("Connection closed before the full response arrived")
        data.extend(chunk)
    return bytes(data)


def read_sensor(host, port, timeout):
    with socket.create_connection((host, port), timeout=timeout) as connection:
        connection.settimeout(timeout)
        connection.sendall(SENSOR_REQUEST)
        header = read_exact(connection, 4)
        if header[:1] != b"\xaa" or header[3] != 0x18:
            raise ValueError(f"Unexpected sensor response header: {header.hex()}")
        payload = read_exact(connection, int.from_bytes(header[1:3], "big"))
    response = header + payload
    if len(response) != 13 or response[4] != 0:
        raise ValueError(f"Unexpected sensor response: {response.hex()}")
    return {
        "temperature_c": int.from_bytes(response[7:9], "big") / 10,
        "humidity_percent": int.from_bytes(response[5:7], "big") / 10,
        "brightness_raw": int.from_bytes(response[9:11], "big"),
        "sensor_status_raw": response[11],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def publish(host, port, topic, message, timeout, client_id, username, password, tls_context=None):
    connect_flags = 0x02
    credentials = b""
    if username is not None:
        connect_flags |= 0x80
        credentials += mqtt_string(username)
    if password is not None:
        connect_flags |= 0x40
        credentials += mqtt_string(password)
    connect_body = (
        mqtt_string("MQTT")
        + bytes((4, connect_flags))
        + struct.pack("!H", 30)
        + mqtt_string(client_id)
        + credentials
    )
    with socket.create_connection((host, port), timeout=timeout) as raw_connection:
        with (tls_context.wrap_socket(raw_connection, server_hostname=host)
              if tls_context is not None else raw_connection) as connection:
            connection.settimeout(timeout)
            connection.sendall(b"\x10" + mqtt_length(len(connect_body)) + connect_body)
            if read_exact(connection, 4) != b"\x20\x02\x00\x00":
                raise ConnectionError("MQTT broker rejected the connection")
            publish_body = mqtt_string(topic) + message.encode("utf-8")
            connection.sendall(b"\x30" + mqtt_length(len(publish_body)) + publish_body)
            connection.sendall(b"\xe0\x00")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device-host", required=True, help="RS-WFIREX4 IP address or hostname")
    parser.add_argument("--device-port", type=int, default=60001)
    parser.add_argument("--mqtt-host", default="localhost")
    parser.add_argument("--mqtt-port", type=int, help="Broker port (default: 1883, or 8883 with TLS)")
    parser.add_argument("--mqtt-tls", action="store_true", help="Enable MQTT over TLS")
    parser.add_argument("--mqtt-ca", help="PEM certificate or CA bundle for broker verification")
    parser.add_argument("--mqtt-insecure", action="store_true", help="Disable TLS certificate and hostname verification (unsafe)")
    parser.add_argument("--topic", default="sensor/wfirex4/home_metrics")
    parser.add_argument("--mqtt-client-id", default=f"wfirex4-{socket.gethostname()}"[:23])
    parser.add_argument("--mqtt-username", default=os.environ.get("WFIREX4_MQTT_USERNAME"))
    parser.add_argument("--mqtt-password", default=os.environ.get("WFIREX4_MQTT_PASSWORD"))
    parser.add_argument("--interval", type=float, default=60)
    parser.add_argument("--timeout", type=float, default=5)
    args = parser.parse_args()
    if args.interval <= 0 or args.timeout <= 0:
        parser.error("--interval and --timeout must be positive")
    if args.mqtt_password is not None and args.mqtt_username is None:
        parser.error("--mqtt-password requires --mqtt-username")

    if args.mqtt_ca and args.mqtt_insecure:
        parser.error("--mqtt-ca and --mqtt-insecure are mutually exclusive")
    if (args.mqtt_ca or args.mqtt_insecure) and not args.mqtt_tls:
        parser.error("--mqtt-ca and --mqtt-insecure require --mqtt-tls")
    if args.mqtt_port is None:
        args.mqtt_port = 8883 if args.mqtt_tls else 1883
    tls_context = None
    if args.mqtt_tls:
        try:
            tls_context = ssl.create_default_context()
            tls_context.minimum_version = ssl.TLSVersion.TLSv1_2
            if args.mqtt_ca:
                tls_context.load_verify_locations(cafile=args.mqtt_ca)
            if args.mqtt_insecure:
                tls_context.check_hostname = False
                tls_context.verify_mode = ssl.CERT_NONE
                print("Warning: MQTT TLS certificate verification is disabled", file=sys.stderr)
        except (OSError, ValueError) as error:
            parser.error(f"MQTT TLS configuration failed: {error}")

    def stop(*_):
        global STOP
        STOP = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    while not STOP:
        started = time.monotonic()
        try:
            reading = read_sensor(args.device_host, args.device_port, args.timeout)
            message = json.dumps(reading, separators=(",", ":"))
            publish(
                args.mqtt_host, args.mqtt_port, args.topic, message, args.timeout,
                args.mqtt_client_id, args.mqtt_username, args.mqtt_password,
                tls_context=tls_context,
            )
            print(message, flush=True)
        except (OSError, ValueError, ConnectionError) as error:
            print(f"Poll failed: {error}", flush=True)
        while not STOP and time.monotonic() - started < args.interval:
            time.sleep(min(0.5, args.interval - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
