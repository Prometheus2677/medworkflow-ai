#!/usr/bin/env bash
set -e

HOST="${HOST:-http://localhost:8003}"
USERNAME="${USERNAME:-alice}"
PASSWORD="${PASSWORD:-secret123}"
PATIENT_ID="${PATIENT_ID:-patient-001}"
QUESTION="${QUESTION:-What is the latest lab result?}"
TOP_K="${TOP_K:-5}"

printf "Using API gateway host: %s\n" "$HOST"

printf '\nRequesting access token for user "%s"...\n' "$USERNAME"
response=$(curl -s -X POST "$HOST/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=$USERNAME&password=$PASSWORD")

printf 'Raw token response:\n%s\n' "$response"

access_token=$(python3 -c 'import json, sys; data=sys.stdin.read(); obj=json.loads(data); print(obj.get("access_token", ""))' <<<"$response")

if [ -z "$access_token" ]; then
  echo "Failed to extract access_token. Response was: $response"
  exit 1
fi

printf '\nToken extracted successfully.\n'

printf '\nCalling /me...\n'
curl -s "$HOST/me" \
  -H "Authorization: Bearer $access_token" \
  -H "Accept: application/json" | python3 -m json.tool

printf '\nCalling /query...\n'
curl -s "$HOST/query" \
  -H "Authorization: Bearer $access_token" \
  -H "Content-Type: application/json" \
  -d "{\"patient_id\": \"$PATIENT_ID\", \"question\": \"$QUESTION\", \"top_k\": $TOP_K}" | python3 -m json.tool

printf '\nDone.\n'
