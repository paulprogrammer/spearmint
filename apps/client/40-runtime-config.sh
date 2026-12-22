#!/bin/sh
set -eu

# Escape backslashes and double quotes for safe JS string interpolation
js_escape() {
  printf '%s' "${1:-}" | sed 's/\\/\\\\/g; s/"/\\"/g; s/\r//g' | tr -d '\n'
}

BASE_URL_ESC="$(js_escape "${BASE_URL:-}")"
DASHBOARD_URL_ESC="$(js_escape "${DASHBOARD_URL:-}")"
KNOWLEDGE_BASE_URL_ESC="$(js_escape "${KNOWLEDGE_BASE_URL:-}")"
API_BASE_URL_ESC="$(js_escape "${API_BASE_URL:-}")"

cat > /tmp/runtime-config.js <<EOF
window.__SPEARMINT_CONFIG__ = {
  BASE_URL: "${BASE_URL_ESC}",
  DASHBOARD_URL: "${DASHBOARD_URL_ESC}",
  KNOWLEDGE_BASE_URL: "${KNOWLEDGE_BASE_URL_ESC}",
  API_BASE_URL: "${API_BASE_URL_ESC}"
};
EOF
