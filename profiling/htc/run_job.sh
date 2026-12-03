#!/bin/bash
# HTCondor executable for one shard; runs inside the qcanopy container (profiling/htc/README.md).
#   run_job.sh KIND PART SHARD REPEAT NAME MEMORY_GB MAX_QUBITS
# Unpacks datasets-KIND.tar.gz (transferred with the job), runs run_shard.py, and packs the
# results into NAME.tar.gz, which HTCondor brings back. Partial results are packed too.
set -uo pipefail
kind=$1 part=$2 shard=$3 rep=$4 name=$5 mem=$6 maxq=${7:-0}

tar xzf "datasets-$kind.tar.gz"
extra=()
if [ "$maxq" != "0" ]; then extra+=(--max-qubits "$maxq"); fi
/opt/venv/bin/python /opt/qcanopy/profiling/htc/run_shard.py --kind "$kind" --part "$part" \
    --shard "$shard" --repeat "$rep" --datasets datasets --out "$name" --memory-gb "$mem" \
    --qcanopy /opt/qcanopy/build/src/cli/qcanopy "${extra[@]}"
status=$?
tar czf "$name.tar.gz" "$name"
rm -rf datasets "$name"
exit $status
