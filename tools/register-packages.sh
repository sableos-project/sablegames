#!/usr/bin/env bash
# Registers every Sable Games package name with the Android Developer Console, or checks that they are.
#
#   bash tools/register-packages.sh status               # is each name registered with our key? (API key)
#   bash tools/register-packages.sh register             # create each name and register our key (OAuth)
#
# The package names come from games/build.gradle.kts, so the list can't drift from the build.
#
# Environment:
#   SABLEGAMES_CERT_SHA256   the signing certificate's SHA-256, 64 hex digits, no colons
#                            (default: the value pinned in tools/check-apks.sh)
#   ADC_API_KEY              status: a Google Cloud API key for the Android Developer ID Status API
#   ADC_ACCESS_TOKEN         register: an OAuth 2.0 access token for the scope
#                            https://www.googleapis.com/auth/androiddeveloperconsole
#                            or set ADC_CLIENT_ID, ADC_CLIENT_SECRET and ADC_REFRESH_TOKEN and the
#                            script gets a fresh token itself
#   ADC_ACCOUNT              register: your developer account number (optional; the script uses the
#                            only VERIFIED account if there is one)
# Needs: bash, curl and jq. No secret is written to disk or printed.
#
# Registration for a name Android has never seen goes straight to IN_REVIEW. For a name it has seen
# the API asks for proof of key ownership (a signed APK); the script says so and leaves that name to
# you. Docs: https://developer.android.com/developer-verification/guides/developer-console-api
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mode="${1:-}"
[[ "$mode" == status || "$mode" == register ]] || { echo "usage: $0 status|register" >&2; exit 2; }
command -v curl >/dev/null && command -v jq >/dev/null || { echo "ERROR: curl and jq are required" >&2; exit 2; }

mapfile -t packages < <(grep -o 'applicationId = "[^"]*"' "$root/games/build.gradle.kts" | cut -d'"' -f2 | sort -u)
[[ ${#packages[@]} -gt 0 ]] || { echo "ERROR: no applicationId found in games/build.gradle.kts" >&2; exit 1; }

cert="${SABLEGAMES_CERT_SHA256:-$(sed -n 's/^expected_cert="${SABLEGAMES_EXPECTED_CERT:-\([0-9a-f]*\)}"/\1/p' "$root/tools/check-apks.sh")}"
cert="$(printf '%s' "$cert" | tr -d ':' | tr 'A-F' 'a-f')"
[[ "$cert" =~ ^[0-9a-f]{64}$ ]] || { echo "ERROR: set SABLEGAMES_CERT_SHA256 to 64 hex digits" >&2; exit 2; }
echo "Certificate SHA-256: $cert"
echo "${#packages[@]} package names"

if [[ "$mode" == status ]]; then
  : "${ADC_API_KEY:?set ADC_API_KEY}"
  bad=0
  for p in "${packages[@]}"; do
    state="$(curl -sS --fail-with-body -H "X-Goog-Api-Key: $ADC_API_KEY" \
      "https://androiddeveloperidstatus.googleapis.com/v1/packages/$p/packageRegistrationStatus:check?certificateFingerprint=$cert" | jq -r .state)"
    printf '%-40s %s\n' "$p" "$state"
    [[ "$state" == REGISTERED ]] || bad=1
  done
  exit "$bad"
fi

token="${ADC_ACCESS_TOKEN:-}"
if [[ -z "$token" ]]; then
  : "${ADC_CLIENT_ID:?set ADC_ACCESS_TOKEN, or ADC_CLIENT_ID, ADC_CLIENT_SECRET and ADC_REFRESH_TOKEN}"
  : "${ADC_CLIENT_SECRET:?}" "${ADC_REFRESH_TOKEN:?}"
  token="$(curl -sS --fail-with-body https://oauth2.googleapis.com/token \
    --data-urlencode "client_id=$ADC_CLIENT_ID" --data-urlencode "client_secret=$ADC_CLIENT_SECRET" \
    --data-urlencode "refresh_token=$ADC_REFRESH_TOKEN" -d grant_type=refresh_token | jq -r .access_token)"
fi
api="https://androiddeveloperconsole.googleapis.com/v1"
call() { curl -sS --fail-with-body -H "Authorization: Bearer $token" -H "Content-Type: application/json; charset=utf-8" "$@"; }

account="${ADC_ACCOUNT:-}"
if [[ -z "$account" ]]; then
  accounts="$(call "$api/developerAccounts" | jq -r '[.developerAccounts[]? | select(.verificationState=="VERIFIED") | .name]')"
  [[ "$(jq length <<<"$accounts")" == 1 ]] || { echo "ERROR: set ADC_ACCOUNT; verified accounts: $accounts" >&2; exit 1; }
  account="$(jq -r '.[0]' <<<"$accounts")"
else
  account="developerAccounts/${account#developerAccounts/}"
fi
echo "Developer account: $account"

todo=()
for p in "${packages[@]}"; do
  if out="$(call -X POST -d '{"name":""}' "$api/$account/androidPackages?androidPackageId=$p" 2>&1)"; then
    echo "created   $p"
  elif grep -q ALREADY_EXISTS <<<"$out"; then
    echo "exists    $p"
  else
    echo "FAILED    $p: $out" >&2; exit 1
  fi
  key="$(call -X POST -d "{\"certificateFingerprintSha256\":\"$cert\"}" "$api/$account/androidPackages/$p/keys" 2>&1)" || {
    if grep -q ALREADY_EXISTS <<<"$key"; then echo "key set   $p"; continue; fi
    echo "FAILED    $p key: $key" >&2; exit 1; }
  state="$(jq -r .state <<<"$key")"
  echo "key $state  $p"
  [[ "$state" == DRAFT ]] && todo+=("$p")
done

if [[ ${#todo[@]} -gt 0 ]]; then
  echo
  echo "These names need proof of key ownership (a signed APK with the verification token), by hand:"
  printf '  %s\n' "${todo[@]}"
  echo "See https://developer.android.com/developer-verification/guides/developer-console-api#verify-ownership-of-a-key"
fi
echo "Check progress with: bash tools/register-packages.sh status"
