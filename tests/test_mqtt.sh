#!/usr/bin/env bash
set -euo pipefail

bashio::config() { :; }
bashio::log.error() { :; }
source gmc3xx_fixed/run.sh

MQTT_CONFIG_DIR="$(mktemp -d)"
trap cleanup EXIT
MANUAL_MQTT_SERVER=broker.example
MANUAL_MQTT_PORT=8884
MANUAL_MQTT_USER=' monitor with spaces'
MANUAL_MQTT_PASSWORD='synthetic # example'
MANUAL_MQTT_TLS=auto

# Stub the process boundary so credentials and TLS options can be checked.
timeout() {
    local config="${XDG_CONFIG_HOME}/mosquitto_pub"
    [[ "$2" == mosquitto_pub ]] || return 1
    [[ "$(ls -ld "$config")" == -rw-------* ]] || return 1
    [[ "$(cat "$config")" == "$(printf -- '-u %s\n-P %s\n' "$MQTT_USER" "$MQTT_PASSWORD")" ]] || return 1
    [[ " $* " != *' -P '* && " $* " != *' -u '* ]] || return 1
    if [[ "$MQTT_SSL" == true ]]; then
        [[ " $* " == *' --tls-use-os-certs '* ]]
    else
        [[ " $* " != *' --tls-use-os-certs '* ]]
    fi
}

resolve_mqtt
[[ "$MQTT_SSL" == true ]]
mqtt_publish_once 'test/topic' '{}'
[[ ! -e "${MQTT_CONFIG_DIR}/mosquitto_pub" ]]

MANUAL_MQTT_SERVER=localhost
resolve_mqtt
[[ "$MQTT_SSL" == false ]]
mqtt_publish_once 'test/topic' '{}'

MQTT_PASSWORD=$'synthetic\n--insecure'
if mqtt_publish_once 'test/topic' '{}'; then
    exit 1
fi
[[ ! -e "${MQTT_CONFIG_DIR}/mosquitto_pub" ]]
