#!/usr/bin/env bash
# Runs a command with ALL output in a log file (public repo: logs are world-readable).
# On failure prints at most 40 short error lines, after dropping anything that could carry key material.
# usage: safe-run.sh <logfile> <command...>
log="$1"; shift
"$@" > "$log" 2>&1
rc=$? # read it here: after "if ...; fi" it is always 0 and a failed step looked like a passed one
if [ "$rc" -eq 0 ]; then
  echo "ok: $1 $2"
  exit 0
fi
echo "FAILED ($rc): $1 $2 - filtered error lines:"
grep -iE "error|failed|ERR!|exception|\[!\]|undefined symbol|referenced from|duplicate symbol|ld: |for architecture|symbol\(s\) not found|^ +\"?_" "$log" \
  | grep -viE "BEGIN|PRIVATE|password|passphrase|token|secret|\.p8|\.p12|\.jks|keystore|mobileprovision|certificate|Authorization|apiKey|https?://[^ ]*\?" \
  | sed -E 's/[A-Za-z0-9+\/=_-]{32,}/[redacted]/g' \
  | cut -c1-200 | head -80
echo "--- linker symbols (names only, no redaction) ---"
grep -iE -B1 -A3 "referenced from|Undefined symbols" "$log" \
  | grep -viE "BEGIN|PRIVATE|password|passphrase|token|secret|\.p8|\.p12|\.jks|keystore|mobileprovision|certificate|Authorization|apiKey|https?://" \
  | cut -c1-400 | head -30
exit "$rc"
