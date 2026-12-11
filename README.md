# wfirex4-mqtt

Poll temperature, relative humidity, and brightness from a RATOC RS-WFIREX4 and publish timestamped readings to MQTT. The script uses only the Python 3 standard library.

This is an unofficial integration. The sensor response format was cross-checked against [Hiroaki Sengoku's RS-WFIREX4 protocol analysis](https://www.gcd.org/blog/2020/09/1357/).

## Quick start

Run the script on a machine that can reach the RS-WFIREX4 and the MQTT broker. Replace the example addresses with your device and broker addresses.

```sh
python3 wfirex4_mqtt.py --device-host 192.168.1.50 --mqtt-host 192.168.1.10
```

For broker authentication, set `WFIREX4_MQTT_USERNAME` and `WFIREX4_MQTT_PASSWORD` in the process environment. The corresponding CLI arguments override these values. Prefer the environment for passwords to keep them out of shell history and process arguments. Both the device connection and MQTT use plaintext TCP. Use them on a trusted network or over a VPN.

| Option | Default |
| --- | --- |
| `--device-host` | Required. Set to the device IP address or hostname. |
| `--device-port` | `60001` |
| `--mqtt-host` | `localhost` |
| `--mqtt-port` | `1883` |
| `--topic` | `sensor/wfirex4/home_metrics` |
| `--mqtt-client-id` | Hostname-based ID |
| `--mqtt-username` | `WFIREX4_MQTT_USERNAME` |
| `--mqtt-password` | `WFIREX4_MQTT_PASSWORD` |
| `--interval` | 60 seconds |
| `--timeout` | 5 seconds |

The script polls continuously until stopped.

## MQTT payload

Each successful poll publishes one JSON message using QoS 0 with retain disabled.

```json
{
  "temperature_c": 22.3,
  "humidity_percent": 54.2,
  "brightness_raw": 11,
  "sensor_status_raw": 255,
  "timestamp": "2026-12-11T15:44:06.626742+00:00"
}
```

`brightness_raw` is the device's brightness reading. `sensor_status_raw` is an uninterpreted byte from the response. A Telegraf MQTT consumer can subscribe to the topic and use `timestamp` as the observation time with the `RFC3339Nano` format before writing to InfluxDB for visualization in Grafana.

## License

[MIT](LICENSE)
