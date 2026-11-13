#!/usr/bin/env bash
set -euo pipefail

START_SERVICES=true
if [[ ${1:-} == "--no-start" ]]; then
  START_SERVICES=false
elif [[ $# -gt 0 ]]; then
  echo "Usage: sudo ./install.sh [--no-start]" >&2
  exit 2
fi

if [[ ${EUID} -ne 0 ]]; then
  echo "Run this installer as root: sudo ./install.sh" >&2
  exit 1
fi

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR=/opt/vistra-security-monitor
CONFIG_DIR=/etc/vistra-security-monitor
STATE_DIR=/var/lib/vistra-security-monitor
CACHE_DIR=/var/cache/vistra-security-monitor
SERVICE_USER=vistra-monitor
CONFIG_SOURCE=${VISTRA_CONFIG_SOURCE:-${SOURCE_DIR}/config.example.json}
ENVIRONMENT_SOURCE=${VISTRA_ENVIRONMENT_SOURCE:-${SOURCE_DIR}/environment.example}
PYPI_INDEX=${VISTRA_PYPI_INDEX:-https://pypi.org/simple}

if ! id "${SERVICE_USER}" >/dev/null 2>&1; then
  useradd --system --home-dir "${STATE_DIR}" --shell /usr/sbin/nologin "${SERVICE_USER}"
fi

for group in adm systemd-journal; do
  if getent group "${group}" >/dev/null; then
    usermod -a -G "${group}" "${SERVICE_USER}"
  fi
done

install -d -m 0755 "${INSTALL_DIR}" "${CONFIG_DIR}"
install -d -m 0700 -o "${SERVICE_USER}" -g "${SERVICE_USER}" "${STATE_DIR}"
install -d -m 0700 -o "${SERVICE_USER}" -g "${SERVICE_USER}" "${CACHE_DIR}"
install -d -m 0755 "${INSTALL_DIR}/security_monitor"
cp -a "${SOURCE_DIR}/security_monitor/." "${INSTALL_DIR}/security_monitor/"
install -m 0644 "${SOURCE_DIR}/requirements.txt" "${INSTALL_DIR}/requirements.txt"

python3 -m venv "${INSTALL_DIR}/venv"
"${INSTALL_DIR}/venv/bin/python" -m pip install \
  --index-url "${PYPI_INDEX}" --upgrade pip
"${INSTALL_DIR}/venv/bin/python" -m pip install \
  --index-url "${PYPI_INDEX}" -r "${INSTALL_DIR}/requirements.txt"

if [[ ! -f "${CONFIG_DIR}/config.json" ]]; then
  install -m 0640 -o root -g "${SERVICE_USER}" \
    "${CONFIG_SOURCE}" "${CONFIG_DIR}/config.json"
fi
if [[ ! -f "${CONFIG_DIR}/environment" ]]; then
  install -m 0640 -o root -g "${SERVICE_USER}" \
    "${ENVIRONMENT_SOURCE}" "${CONFIG_DIR}/environment"
fi

for unit in "${SOURCE_DIR}"/systemd/*.service "${SOURCE_DIR}"/systemd/*.timer; do
  install -m 0644 "${unit}" "/etc/systemd/system/$(basename "${unit}")"
done
chown -R root:root "${INSTALL_DIR}"

env PYTHONPATH="${INSTALL_DIR}" "${INSTALL_DIR}/venv/bin/python" -m security_monitor \
  --config "${CONFIG_DIR}/config.json" --check-config

systemctl daemon-reload
if [[ ${START_SERVICES} == true ]]; then
  systemctl enable vistra-security-monitor.service
  systemctl restart vistra-security-monitor.service
  systemctl enable --now vistra-vps-metrics.timer vistra-cache-cleanup.timer
  systemctl start vistra-vps-metrics.service
else
  systemctl stop vistra-security-monitor.service \
    vistra-vps-metrics.timer vistra-cache-cleanup.timer 2>/dev/null || true
fi

echo "Installed. Check status with: systemctl status vistra-security-monitor"
echo "Check jobs with: systemctl list-timers 'vistra-*'"
echo "Follow logs with: journalctl -u vistra-security-monitor -f"
