#!/bin/bash
# genr/run.sh — runs one GenR scan session:  radio -> rest -> fmri
#
#   ./run.sh            start dialog: participant info (always entered fresh)
#                       + where to start: Radio, or a Rest/Task run to resume
#   ./run.sh fmri 2     same dialog, with 'Start at' pre-set to Task run 2
#
# Each step only starts when the previous one finished all its runs.
# Cancel/Abort in any dialog, Esc/q during a task, or a crash stops the chain;
# just run ./run.sh again and pick where to continue.

genrDir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${genrDir}/config.sh"
# Call the venv's python directly instead of relying on bin/activate
# (activate breaks when a venv is moved, e.g. from OneDrive to Documents)
PY="${uvDir}/bin/python"
if ! "${PY}" -c "import psychopy" 2>/dev/null; then
    echo "*** Cannot import psychopy with ${PY} — check uvDir in config.sh ***"
    exit 1
fi
echo "Python: ${PY} ($("${PY}" --version 2>&1))"
export PYTHONPATH="${PYTHONPATH}:${mdtbDir}:${mdtbDir}/MultiTaskBattery"

# Tells rest/fmri to take the participant info from the session file instead of asking again
export GENR_CHAIN=1

sessionFile="${genrDir}/output/current_session.json"
doneFile="${genrDir}/output/.step_done"

# --- start dialog: participant info + where to start -------------------------
echo "Opening start dialog..."
choiceFile="$(mktemp)"
"${PY}" "${genrDir}/start.py" "${choiceFile}" "$@" || { rm -f "${choiceFile}"; echo "Start cancelled."; exit 2; }
read -r startStep startRun < "${choiceFile}"
rm -f "${choiceFile}"

case "${startStep}" in
    radio) steps=(radio rest fmri) ;;
    rest)  steps=(rest fmri) ;;
    fmri)  steps=(fmri) ;;
    *) echo "Unknown start step '${startStep}' (use radio, rest or fmri)"; exit 1 ;;
esac

echo "Participant info (${sessionFile}):"
cat "${sessionFile}"; echo

# --- run the chain -----------------------------------------------------------
n=${#steps[@]}
sessionStart=$(date +%s)
summary=()

for i in "${!steps[@]}"; do
    step=${steps[$i]}
    run=1; [ $i -eq 0 ] && run=${startRun}      # only the first step can start mid-way
    label="${step}"; [ "${step}" != "radio" ] && label="${step} (from run ${run})"

    echo
    echo "=================================================================="
    echo "  [$((i+1))/${n}]  ${label}    started $(date +%H:%M:%S)"
    echo "=================================================================="
    t0=$(date +%s)

    rm -f "${doneFile}"
    (cd "${genrDir}/${step}" && GENR_START_RUN=${run} "${PY}" run.py)
    rc=$?

    # Esc/q inside a task quits with exit code 0 but without finishing all runs
    if [ ${rc} -eq 0 ] && [ "${step}" != "radio" ] && [ ! -f "${doneFile}" ]; then
        echo "*** ${step} quit before all runs were done ***"
        rc=3
    fi

    dur=$(( $(date +%s) - t0 ))
    summary+=("$(printf '  [%d/%d] %-6s %3dm%02ds  exit %d' $((i+1)) ${n} "${step}" $((dur/60)) $((dur%60)) ${rc})")

    if [ ${rc} -ne 0 ]; then
        echo
        echo "*** ${step} stopped (exit code ${rc}) — session halted. ***"
        echo "    To continue: ./run.sh  -> the start dialog suggests the next run"
        printf '%s\n' "${summary[@]}"
        exit ${rc}
    fi
done

total=$(( $(date +%s) - sessionStart ))
echo
echo "=================================================================="
echo "  Session complete  ($((total/60))m$(printf '%02d' $((total%60)))s total)"
printf '%s\n' "${summary[@]}"
echo "=================================================================="
