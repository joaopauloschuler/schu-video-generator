# Sourced by setup.sh and setup_image.sh (both define stamp first); setup_session.py uploads it.
# ensure_hf: installs the hf CLI + hf_xet only when one is missing, under one flock, so the two
#   scripts never run pip at once and a rerun never upgrades hf under the other's download.
# dl REPO FILE: hf download into /content/hf/REPO; on failure retries after each of DL_PAUSES
#   seconds (hf download resumes), then prints the last attempt's last lines. Always ends with the
#   milestone "### ... DL done REPO/FILE in Ns rc=N" (rc=0: downloaded).
HF_LOCK=${HF_LOCK:-/content/.vidgen_hf_install.lock}
DL_PAUSES=${DL_PAUSES:-"10 30 60"}

ensure_hf() {
  (
    flock 9
    if command -v hf >/dev/null 2>&1 && python -c "import hf_xet" >/dev/null 2>&1; then
      stamp "hf CLI present"
    else
      stamp "pip: huggingface_hub (hf CLI + xet)"
      pip install -q "huggingface_hub[hf_xet]" hf_transfer
    fi
  ) 9>"$HF_LOCK"
}

dl() {
  local s rc try=1 out pause
  s=$(date +%s)
  out=$(mktemp)
  hf download "$1" "$2" --local-dir "/content/hf/$1" >"$out" 2>&1; rc=$?
  for pause in $DL_PAUSES; do
    [ "$rc" -eq 0 ] && break
    stamp "DL retry $1/$2 in ${pause}s (try $try rc=$rc)"
    sleep "$pause"
    try=$((try + 1))
    hf download "$1" "$2" --local-dir "/content/hf/$1" >"$out" 2>&1; rc=$?
  done
  if [ "$rc" -ne 0 ]; then
    stamp "DL FAILED $1/$2 after $try tries; last lines of the last try:"
    tr '\r' '\n' <"$out" | grep -v '^[[:space:]]*$' | tail -n 12 | sed 's/^/    /'
  fi
  rm -f "$out"
  stamp "DL done $1/$2 in $(( $(date +%s) - s ))s rc=$rc"
}
