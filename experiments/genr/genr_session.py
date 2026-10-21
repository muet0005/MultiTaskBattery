"""Shared participant/session info for a GenR scan session.

Flow (started with genr/run.sh):  start dialog -> radio -> rest -> fmri

  * the start dialog (genr/start.py) always asks the participant info
    (fresh, never pre-filled) and where to start: the radio, or a specific
    rest/fmri run to resume a session that was stopped

  * the participant info is saved to genr/output/current_session.json
  * rest and fmri read that file instead of asking again, and show an
    OK dialog before each run; after OK the run waits for the TTL pulse.

When rest/run.sh or fmri/run.sh is started on its own (not via genr/run.sh)
the participant dialog is shown there instead, as before.
"""
import os
import re
import sys
import json
from datetime import datetime
from pathlib import Path

GENR_DIR = Path(__file__).resolve().parent
SESSION_FILE = GENR_DIR / 'output' / 'current_session.json'

DONE_FILE = GENR_DIR / 'output' / '.step_done'   # written when rest/fmri finish all runs

# Imaging runs per step -- the single place to change them (used by run.py and the start dialog)
NUM_RUNS = {'rest': 2, 'fmri': 3}
LABELS = {'radio': 'Radio', 'rest': 'Rest', 'fmri': 'Task'}

GENDERS = ['Man', 'Vrouw', 'non-Binary']
LANGUAGES = ['nl', 'en']

# Exit code that tells genr/run.sh to stop the chain (operator pressed Cancel/Abort)
ABORT_EXIT_CODE = 2


def abort(msg):
    print(f"\n*** {msg} - session aborted ***")
    sys.exit(ABORT_EXIT_CODE)


def ask_participant_info():
    """Participant dialog on its own (radio / rest / fmri started without run.sh)."""
    session, _ = participant_dialog('GenR - participant info')
    return session


def participant_dialog(title, texts=(), start_choices=None, start_initial=None):
    """Participant dialog, always starting from empty fields (same fields as
    Experiment.confirm_run_info_genr). With start_choices it also has a
    'Start at:' dropdown (used by the start dialog of run.sh).
    Re-asks with an error message instead of quitting on a typo.
    Returns (session dict, chosen start label or None); exits on Cancel."""
    from psychopy import gui

    values = ['R', GENDERS[0], '', '', '', LANGUAGES[0]]
    start_label = start_initial
    error = ''
    while True:
        dlg = gui.Dlg(title=title)
        for t in texts:
            dlg.addText(t)
        if error:
            dlg.addText(f'!! {error}')
        if start_choices:
            dlg.addField('Start at:', choices=start_choices, initial=start_label)
        dlg.addField('Rnummer:', initial=values[0])
        dlg.addField('Gender', choices=GENDERS, initial=values[1])
        dlg.addField('Year of Birth (YYYY):', initial=values[2])
        dlg.addField('Month of Birth (MM):', initial=values[3])
        dlg.addField('Day of Birth (DD):', initial=values[4])
        dlg.addField('Language:', choices=LANGUAGES, initial=values[5])
        dlg.show()
        if not dlg.OK:
            abort('Participant info cancelled')

        # read the answers by position: iterating dlg.data gives the field labels
        n_fields = 7 if start_choices else 6
        data = [str(dlg.data[i]).strip() for i in range(n_fields)]
        if start_choices:
            start_label, data = data[0], data[1:]
        values = data[:6]
        subj_id, gender, yyyy, mm, dd, language = values

        if not re.fullmatch(r'R\d{6}', subj_id):
            error = f"Rnummer '{subj_id}' must be R followed by 6 digits"
            continue
        try:
            dob = datetime(int(yyyy), int(mm), int(dd))
        except ValueError:
            error = f"Date of birth '{yyyy}-{mm}-{dd}' is not a valid date"
            continue
        if not 1900 < dob.year <= datetime.now().year:
            error = f"Year of birth {dob.year} looks wrong"
            continue
        break

    session = {
        'subj_id': subj_id,
        'gender': gender,
        'dob': dob.strftime('%Y-%m-%d'),
        'language': language,
        'session_timestamp': datetime.now().strftime('%Y-%m-%d_%H-%M-%S'),
    }
    print(f"Session initialized -> Participant: {subj_id} | Language: {language}")
    return session, start_label


def save_session(session):
    """Write the session to current_session.json (read by rest/fmri) and keep
    a permanent copy in genr/output/<subj_id>/<timestamp>/session_info.json."""
    archive = GENR_DIR / 'output' / session['subj_id'] / session['session_timestamp'] / 'session_info.json'
    for f in (SESSION_FILE, archive):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(session, indent=2))
    print(f"Session info saved to {archive}")


def get_session():
    """Session for rest/fmri: from the radio when started via genr/run.sh,
    otherwise ask for it here (task started on its own)."""
    if os.environ.get('GENR_CHAIN') == '1':
        if not SESSION_FILE.exists():
            abort(f'No session file found at {SESSION_FILE}')
        session = json.loads(SESSION_FILE.read_text())
        print(f"Using participant info from the start dialog -> Participant: {session['subj_id']} | Language: {session['language']}")
        return session
    session = ask_participant_info()
    save_session(session)
    return session


def apply_session(my_Exp, session):
    """Set the same attributes confirm_run_info_genr() would have set."""
    my_Exp.subj_id = session['subj_id']
    my_Exp.gender = session['gender']
    my_Exp.dob = datetime.strptime(session['dob'], '%Y-%m-%d')
    my_Exp.language = session['language']
    my_Exp.wait_ttl = True


def wait_for_operator(my_Exp, label, run_idx, num_runs):
    """OK dialog before a run. After OK: give the task window keyboard focus
    again and drop any keys/TTLs that arrived during the pre-scans, so the
    run starts on the next real TTL."""
    from psychopy import gui, event

    title = f'Ready - {label} run {run_idx}/{num_runs}'
    try:
        dlg = gui.Dlg(title=title, labelButtonOK='  OK  ', labelButtonCancel='Abort session')
    except TypeError:
        dlg = gui.Dlg(title=title)
    dlg.addText(f'Participant: {my_Exp.subj_id}')
    dlg.addText(f'Next: {label} run {run_idx} of {num_runs}')
    dlg.addText('Press OK when the pre-scans are done.')
    dlg.addText('The task will then wait for the scanner trigger (TTL).')
    print(f"\nWaiting for operator: {title}")
    dlg.show()
    if not dlg.OK:
        abort(f'{label} run {run_idx} cancelled by operator')

    focus_task_window(my_Exp.screen.window)
    event.clearEvents()


def focus_task_window(win):
    """Give the task window keyboard focus, so the scanner's TTL key ('5')
    reaches it without clicking on the presentation screen first."""
    try:
        if sys.platform == 'darwin':
            # macOS hands focus back to the Terminal after a dialog closes;
            # bring this Python app to the front first, then the window.
            from pyglet.libs.darwin.cocoapy import ObjCClass
            ObjCClass('NSApplication').sharedApplication().activateIgnoringOtherApps_(True)
        win.winHandle.activate()
    except Exception as e:
        print(f"(could not give the task window focus: {e} - click on it before the TTL)")


# ---------------------------------------------------------------------------
# Starting / resuming
# ---------------------------------------------------------------------------
def load_current_session():
    """The last saved session, or None."""
    if not SESSION_FILE.exists():
        return None
    try:
        return json.loads(SESSION_FILE.read_text())
    except Exception:
        return None


def completed_runs(step, session):
    """Run numbers of `step` ('rest'/'fmri') that finished for this session,
    read from the run data file that Experiment.run() appends to."""
    import csv
    subj, ts = session['subj_id'], session['session_timestamp']
    f = GENR_DIR / step / 'output' / subj / ts / f'{subj}_{ts}.tsv'
    if not f.exists():
        return []
    with open(f, newline='') as fh:
        return sorted({int(float(r['run_num'])) for r in csv.DictReader(fh, delimiter='\t') if r.get('run_num')})


def session_age_hours(session):
    started = datetime.strptime(session['session_timestamp'], '%Y-%m-%d_%H-%M-%S')
    return (datetime.now() - started).total_seconds() / 3600


def start_options():
    """[(label, step, run)] in session order."""
    opts = [('Radio', 'radio', 1)]
    for step in ('rest', 'fmri'):
        opts += [(f'{LABELS[step]} run {r}', step, r) for r in range(1, NUM_RUNS[step] + 1)]
    return opts


def suggest_start(session):
    """Option label to pre-select: the first run not yet done in the current
    session, or the radio if there is no recent unfinished session."""
    if session is None or session_age_hours(session) > 12:
        return start_options()[0][0]
    for label, step, run in start_options()[1:]:
        if run not in completed_runs(step, session):
            return label
    return start_options()[0][0]          # everything done -> next participant


def start_run_from_env(num_runs):
    """Run to start at (GENR_START_RUN, set by run.sh for a resumed step)."""
    try:
        r = int(os.environ.get('GENR_START_RUN', '1'))
    except ValueError:
        r = 1
    return min(max(r, 1), num_runs)


def mark_step_done():
    """Tell run.sh this step finished all its runs (Esc/q mid-run skips this)."""
    DONE_FILE.parent.mkdir(parents=True, exist_ok=True)
    DONE_FILE.write_text(datetime.now().isoformat())
