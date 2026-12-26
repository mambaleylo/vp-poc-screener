#!/usr/bin/env bash
# CAS candidate only. Common workflow supplies freshly downloaded Binance data.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO="${REPO:-$(cd "$HERE/../.." && pwd)}"
: "${DATA:?Set DATA to a fresh data/ directory containing 1h and funding}"
: "${OUT:?Set OUT to a new directory OUTSIDE the repo}"
CUT_AT="${CUT_AT:-${YEAR:?Set YEAR or CUT_AT}-01-01}"
args=(--repo "$REPO" --data "$DATA" --out "$OUT" --cut-at "$CUT_AT")
[ -z "${TRAIN_TO:-}" ] || args+=(--train-to "$TRAIN_TO")
[ -z "${OLD_DATA_CUT:-}" ] || args+=(--old-data-cut "$OLD_DATA_CUT")
[ -z "${VALIDATE_FROM:-}" ] || args+=(--validate-from "$VALIDATE_FROM")
python3 "$HERE/yearly_cas.py" "${args[@]}"
