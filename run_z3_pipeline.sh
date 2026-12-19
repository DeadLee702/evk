#!/usr/bin/env bash
set -euo pipefail

# run_z3_pipeline.sh - deterministic demo driver for Z3 components
# Usage:
#   ./run_z3_pipeline.sh [--run-kill-vector-test]
#
# Environment overrides:
#   Z3_EVK_PATH (legacy Z12_EVK_PATH is also accepted)
#   Z3_GEMINI_PATH (legacy Z12_GEMINI_PATH is also accepted)
#   Z3_ACM_PATH (legacy Z12_ACM_PATH is also accepted)
#   FIXTURE_PATH

# Deterministic environment
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-1700000000}"  # fixed epoch (deterministic)
export TZ=UTC
export LANG=C
export LC_ALL=C

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EVK_PATH="${Z3_EVK_PATH:-${Z12_EVK_PATH:-$SCRIPT_DIR}}"
GEMINI_PATH="${Z3_GEMINI_PATH:-${Z12_GEMINI_PATH:-$SCRIPT_DIR/../gemini-box}}"
ACM_PATH="${Z3_ACM_PATH:-${Z12_ACM_PATH:-$SCRIPT_DIR/../adversarial-compliance-matrix}}"

# Output files (overwrite each run)
OUT_JSON="$SCRIPT_DIR/z3_demo_report.json"
OUT_HTML="$SCRIPT_DIR/z3_demo_report.html"
OUT_EVIDENCE="$SCRIPT_DIR/z3_demo_evidence.html"

RUN_KV_TEST=0
if [[ "${1:-}" == "--run-kill-vector-test" ]]; then
  RUN_KV_TEST=1
fi

# Use one raw incident fixture for Gemini-Box and ACM, and a separate EVK
# evidence bundle for its archive-integrity check.
FIXTURE_PATH="${FIXTURE_PATH:-}"
if [[ -z "$FIXTURE_PATH" ]]; then
  FIXTURE_PATH="$ACM_PATH/test/incident_clean.evkp"
fi

if [[ -z "$FIXTURE_PATH" || ! -f "$FIXTURE_PATH" ]]; then
  echo "ERROR: incident fixture not found. Set FIXTURE_PATH to a status-code fixture."
  exit 2
fi

EVK_FIXTURE_PATH="${EVK_FIXTURE_PATH:-$EVK_PATH/fixtures/sample.evkp}"
if [[ ! -f "$EVK_FIXTURE_PATH" ]]; then
  echo "ERROR: EVK bundle not found. Set EVK_FIXTURE_PATH to a valid .evkp archive."
  exit 2
fi

echo "Using:"
echo "  EVK_PATH   = $EVK_PATH"
echo "  GEMINI_PATH= $GEMINI_PATH"
echo "  ACM_PATH   = $ACM_PATH"
echo "  INCIDENT_FIXTURE = $FIXTURE_PATH"
echo "  EVK_FIXTURE      = $EVK_FIXTURE_PATH"
echo "  SOURCE_DATE_EPOCH = $SOURCE_DATE_EPOCH"
echo

# Helper: run and capture stdout/stderr/rc
run_capture() {
  local label="$1"; shift
  local cwd="${1:-}"; shift || true
  local cmd=( "$@" )
  echo ">>> [$label] ${cmd[*]}"
  local tmp_out tmp_err
  tmp_out="$(mktemp)"; tmp_err="$(mktemp)"
  if [[ -n "$cwd" ]]; then
    if (cd "$cwd" && "${cmd[@]}" >"$tmp_out" 2>"$tmp_err"); then
      rc=0
    else
      rc=$?
    fi
  else
    if "${cmd[@]}" >"$tmp_out" 2>"$tmp_err"; then
      rc=0
    else
      rc=$?
    fi
  fi
  out="$(cat "$tmp_out")"
  err="$(cat "$tmp_err")"
  rm -f "$tmp_out" "$tmp_err"
  printf -v __LAST_RC "%d" "$rc"
  printf -v __LAST_OUT "%s" "$out"
  printf -v __LAST_ERR "%s" "$err"
}

stages=()

# Stage: build EVK
run_capture "EVK: cargo build" "$EVK_PATH" cargo build --release
stages+=("EVK: cargo build|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")

# Optional kill vector test
if [[ "$RUN_KV_TEST" -eq 1 ]]; then
  run_capture "EVK: make test_killswitch" "$EVK_PATH" make test_killswitch
  stages+=("EVK: make test_killswitch|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
fi

# Stage: build Gemini-Box
run_capture "GEMINI-BOX: cargo build" "$GEMINI_PATH" cargo build --release
stages+=("GEMINI-BOX: cargo build|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")

# Stage: build ACM
run_capture "ACM: cargo build" "$ACM_PATH" cargo build --release
stages+=("ACM: cargo build|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")

# Stage: verify the shared Esperanto v1 contract in all three rooms
run_capture "Esperanto: schema parity" "$EVK_PATH" cmp \
  "$EVK_PATH/protocol/esperanto-v1.schema.json" \
  "$GEMINI_PATH/protocol/esperanto-v1.schema.json"
stages+=("Esperanto: schema parity|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "Esperanto: ACM schema parity" "$EVK_PATH" cmp \
  "$EVK_PATH/protocol/esperanto-v1.schema.json" \
  "$ACM_PATH/protocol/esperanto-v1.schema.json"
stages+=("Esperanto: ACM schema parity|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "Esperanto: signed fixture parity" "$EVK_PATH" cmp \
  "$EVK_PATH/protocol/examples/analysis.json" \
  "$GEMINI_PATH/protocol/examples/analysis.json"
stages+=("Esperanto: signed fixture parity|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "Esperanto: ACM fixture parity" "$EVK_PATH" cmp \
  "$EVK_PATH/protocol/examples/analysis.json" \
  "$ACM_PATH/protocol/examples/analysis.json"
stages+=("Esperanto: ACM fixture parity|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "Esperanto: evidence fixture parity" "$EVK_PATH" cmp \
  "$EVK_PATH/protocol/examples/analysis.evidence" \
  "$GEMINI_PATH/protocol/examples/analysis.evidence"
stages+=("Esperanto: evidence fixture parity|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "Esperanto: ACM evidence parity" "$EVK_PATH" cmp \
  "$EVK_PATH/protocol/examples/analysis.evidence" \
  "$ACM_PATH/protocol/examples/analysis.evidence"
stages+=("Esperanto: ACM evidence parity|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "Esperanto: public key parity" "$EVK_PATH" cmp \
  "$EVK_PATH/protocol/examples/analysis.pubkey.hex" \
  "$GEMINI_PATH/protocol/examples/analysis.pubkey.hex"
stages+=("Esperanto: public key parity|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "Esperanto: ACM public key parity" "$EVK_PATH" cmp \
  "$EVK_PATH/protocol/examples/analysis.pubkey.hex" \
  "$ACM_PATH/protocol/examples/analysis.pubkey.hex"
stages+=("Esperanto: ACM public key parity|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "EVK: validate Esperanto message" "$EVK_PATH" \
  "$EVK_PATH/target/release/evk" validate-message \
  --message "$EVK_PATH/protocol/examples/analysis.json"
stages+=("EVK: validate Esperanto message|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "Gemini-Box: validate Esperanto message" "$GEMINI_PATH" \
  "$GEMINI_PATH/target/release/analyze" --validate-message \
  "$GEMINI_PATH/protocol/examples/analysis.json"
stages+=("Gemini-Box: validate Esperanto message|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "ACM: validate Esperanto message" "$ACM_PATH" \
  "$ACM_PATH/target/release/acm" validate-message \
  "$ACM_PATH/protocol/examples/analysis.json"
stages+=("ACM: validate Esperanto message|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
ESPERANTO_EVIDENCE="$EVK_PATH/protocol/examples/analysis.evidence"
ESPERANTO_PUBLIC_KEY="$(tr -d '\r\n' < "$EVK_PATH/protocol/examples/analysis.pubkey.hex")"
run_capture "EVK: verify Esperanto signature" "$EVK_PATH" \
  "$EVK_PATH/target/release/evk" verify-message \
  --message "$EVK_PATH/protocol/examples/analysis.json" \
  --evidence "$ESPERANTO_EVIDENCE" \
  --origin Gemini-Box \
  --key-id example-gemini-box-key \
  --public-key-hex "$ESPERANTO_PUBLIC_KEY"
stages+=("EVK: verify Esperanto signature|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "Gemini-Box: verify Esperanto signature" "$GEMINI_PATH" \
  "$GEMINI_PATH/target/release/analyze" --verify-message \
  "$GEMINI_PATH/protocol/examples/analysis.json" \
  --evidence "$GEMINI_PATH/protocol/examples/analysis.evidence" \
  --origin Gemini-Box \
  --key-id example-gemini-box-key \
  --public-key-hex "$ESPERANTO_PUBLIC_KEY"
stages+=("Gemini-Box: verify Esperanto signature|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")
run_capture "ACM: verify Esperanto signature" "$ACM_PATH" \
  "$ACM_PATH/target/release/acm" verify-message \
  "$ACM_PATH/protocol/examples/analysis.json" \
  "$ACM_PATH/protocol/examples/analysis.evidence" \
  Gemini-Box example-gemini-box-key "$ESPERANTO_PUBLIC_KEY"
stages+=("ACM: verify Esperanto signature|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")

# Stage: run Gemini-Box analyze on fixture
GEMINI_BIN="$GEMINI_PATH/target/release/analyze"
if [[ -x "$GEMINI_BIN" ]]; then
  run_capture "GEMINI-BOX: analyze (bin)" "$GEMINI_PATH" "$GEMINI_BIN" "$FIXTURE_PATH"
else
  run_capture "GEMINI-BOX: analyze (cargo run)" "$GEMINI_PATH" cargo run --release --bin analyze -- "$FIXTURE_PATH"
fi
stages+=("GEMINI-BOX: analyze|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")

# Stage: EVK verify (cert)
EVK_BIN="$EVK_PATH/target/release/evk"
if [[ -x "$EVK_BIN" ]]; then
  run_capture "EVK: verify (bin)" "$EVK_PATH" "$EVK_BIN" verify --bundle "$EVK_FIXTURE_PATH" --cert
else
  run_capture "EVK: verify (cargo run)" "$EVK_PATH" cargo run --release -- verify --bundle "$EVK_FIXTURE_PATH" --cert
fi
stages+=("EVK: verify|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")

# Stage: ACM verify (--json)
ACM_BIN="$ACM_PATH/target/release/acm"
if [[ -x "$ACM_BIN" ]]; then
  run_capture "ACM: verify (bin)" "$ACM_PATH" "$ACM_BIN" verify "$FIXTURE_PATH" --json
else
  run_capture "ACM: verify (cargo run)" "$ACM_PATH" cargo run --release --bin acm -- verify "$FIXTURE_PATH" --json
fi
stages+=("ACM: verify|$__LAST_RC|$__LAST_OUT|$__LAST_ERR")

# Produce JSON, HTML, Evidence HTML
timestamp="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
summary_evk="PASS"
summary_gem="PASS"
summary_acm="PASS"
summary_esperanto="PASS"

jq_escape() { python3 - <<PY
import json,sys
s=sys.stdin.read()
print(json.dumps(s))
PY
}

json_entries=()
for s in "${stages[@]}"; do
  IFS='|' read -r name rc out err <<< "$s"
  pass_flag="false"
  if [[ "$rc" -eq 0 ]]; then pass_flag="true"; fi
  case "$name" in
    "Esperanto:"*|*"validate Esperanto message"*)
      if [[ "$pass_flag" != "true" ]]; then summary_esperanto="FAIL"; fi
      ;;
    *"verify Esperanto signature")
      if [[ "$pass_flag" != "true" ]]; then summary_esperanto="FAIL"; fi
      ;;
    "EVK:"*)
      if [[ "$pass_flag" != "true" ]]; then summary_evk="FAIL"; fi
      ;;
    "GEMINI-BOX:"*)
      if [[ "$pass_flag" != "true" ]]; then summary_gem="FAIL"; fi
      ;;
    "ACM:"*)
      if [[ "$pass_flag" != "true" ]]; then summary_acm="FAIL"; fi
      ;;
  esac
  json_entries+=("{\"name\":$(printf '%q' "$name"),\"pass\":$pass_flag,\"rc\":$rc,\"output\":$(jq_escape <<<"$out"),\"error\":$(jq_escape <<<"$err"),\"timestamp\":\"$timestamp\"}")
done

{
  echo "{"
  echo "  \"generated_at\": $(jq_escape <<<"$timestamp"),"
  echo "  \"evk_path\": $(jq_escape <<<"$EVK_PATH"),"
  echo "  \"gemini_path\": $(jq_escape <<<"$GEMINI_PATH"),"
  echo "  \"acm_path\": $(jq_escape <<<"$ACM_PATH"),"
  echo "  \"incident_fixture\": $(jq_escape <<<"$FIXTURE_PATH"),"
  echo "  \"evk_fixture\": $(jq_escape <<<"$EVK_FIXTURE_PATH"),"
  echo "  \"stages\": ["
  sep=""
  for e in "${json_entries[@]}"; do
    echo "    $sep$e"
    sep="," 
  done
  echo "  ],"
  echo "  \"summary\": {"
  echo "    \"EVK\": $(jq_escape <<<"$summary_evk"),"
  echo "    \"GEMINI-BOX\": $(jq_escape <<<"$summary_gem"),"
  echo "    \"COMPLIANCE_MATRIX\": $(jq_escape <<<"$summary_acm"),"
  echo "    \"ESPERANTO\": $(jq_escape <<<"$summary_esperanto")"
  echo "  }"
  echo "}"
} > "$OUT_JSON"

# Create HTML summary
cat > "$OUT_HTML" <<HTML
<!doctype html>
<html>
<head><meta charset="utf-8"><title>Z3 Demo Report</title>
<style>body{font-family:Arial,Helvetica,sans-serif;margin:18px}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccc;padding:8px;text-align:left}th{background:#f6f6f6}</style>
</head>
<body>
<h1>Z3 PLATFORM STATUS</h1>
<p>Generated: $timestamp (SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH)</p>
<table>
<tr><th>Component</th><th>Status</th><th>Return Code</th><th>Output (truncated)</th></tr>
HTML

for s in "${stages[@]}"; do
  IFS='|' read -r name rc out err <<< "$s"
  if [[ "$rc" -eq 0 ]]; then status="PASS"; else status="FAIL"; fi
  out_short="$(printf "%s" "$out" | sed -n '1,200p' | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g')"
  printf "<tr><td>%s</td><td>%s</td><td>%s</td><td><pre>%s</pre></td></tr>\n" "$name" "$status" "$rc" "$out_short" >> "$OUT_HTML"

done

cat >> "$OUT_HTML" <<HTML
</table>
<p>JSON report: <code>$(basename "$OUT_JSON")</code></p>
<p>Evidence report (PDF-ready): <code>$(basename "$OUT_EVIDENCE")</code></p>
</body>
</html>
HTML

# Create Evidence HTML (printable)
cat > "$OUT_EVIDENCE" <<HTML
<!doctype html>
<html>
<head><meta charset="utf-8"><title>Z3 Evidence Report</title>
<style>body{font-family: Helvetica,Arial,sans-serif;margin:18px}pre{background:#fafafa;border:1px solid #eee;padding:12px;overflow:auto}</style>
</head>
<body>
<h1>Z3 EVIDENCE REPORT</h1>
<p>Generated: $timestamp (SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH)</p>
HTML

for s in "${stages[@]}"; do
  IFS='|' read -r name rc out err <<< "$s"
  if [[ "$rc" -eq 0 ]]; then status="PASS"; else status="FAIL"; fi
  cat >> "$OUT_EVIDENCE" <<HTML
<h2>$name — $status (rc=$rc)</h2>
<h3>stdout</h3>
<pre>$(printf "%s" "$out" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g')</pre>
<h3>stderr</h3>
<pre>$(printf "%s" "$err" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g')</pre>
HTML

done

cat >> "$OUT_EVIDENCE" <<HTML
</body>
</html>
HTML

# Print final short status to stdout
echo
echo "Z3 PLATFORM STATUS"
echo
echo "EVK:    $summary_evk"
echo "GEMINI-BOX: $summary_gem"
echo "COMPLIANCE MATRIX: $summary_acm"
echo "ESPERANTO: $summary_esperanto"
echo
echo "Reports:"
echo "  JSON:    $OUT_JSON"
echo "  HTML:    $OUT_HTML"
echo "  EVIDENCE: $OUT_EVIDENCE"

if [[ "$summary_evk" == "PASS" && "$summary_gem" == "PASS" && "$summary_acm" == "PASS" && "$summary_esperanto" == "PASS" ]]; then
  exit 0
else
  exit 1
fi
