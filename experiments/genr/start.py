"""Start dialog for genr/run.sh: participant info (always entered fresh) +
where to start.

  Radio                    -> radio -> rest -> fmri
  Rest run N / Task run N  -> resume from that run, then continue the chain

Resuming with the same Rnummer as the last session (< 12 h old) keeps that
session's timestamp, so all runs end up in the same output folder.

Usage: start.py <out_file> [step run]   (step/run only pre-select 'Start at')
Writes "<step> <run>" to out_file.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import genr_session as gs

out_file = Path(sys.argv[1])
prev = gs.load_current_session()
options = gs.start_options()
labels = [o[0] for o in options]

# Pre-selected start: from the command line (./run.sh fmri 2), else the next run not done
initial = gs.suggest_start(prev)
if len(sys.argv) >= 3:
    wanted = [o[0] for o in options if o[1] == sys.argv[2] and str(o[2]) == (sys.argv[3] if len(sys.argv) > 3 else '1')]
    initial = wanted[0] if wanted else initial

texts = []
if prev:
    texts.append(f"Last session: {prev['subj_id']}   (started {prev['session_timestamp']})")
    texts.append('   |   '.join(
        f"{gs.LABELS[s]} runs done: {', '.join(map(str, gs.completed_runs(s, prev))) or 'none'}"
        for s in ('rest', 'fmri')))

session, label = gs.participant_dialog('GenR - start session', texts=texts,
                                       start_choices=labels, start_initial=initial)
_, step, run = options[labels.index(label)]

# Resuming the same participant's recent session: keep its timestamp/folder
if (step != 'radio' and prev and prev['subj_id'] == session['subj_id']
        and gs.session_age_hours(prev) <= 12):
    session['session_timestamp'] = prev['session_timestamp']
    for k in ('gender', 'dob', 'language'):
        if prev.get(k) != session[k]:
            print(f"Note: {k} changed from {prev.get(k)} to {session[k]}")
    print(f"Resuming session {session['session_timestamp']} of {session['subj_id']}")

gs.save_session(session)
print(f"Start at: {label}  ({session['subj_id']})")
out_file.write_text(f'{step} {run}\n')
