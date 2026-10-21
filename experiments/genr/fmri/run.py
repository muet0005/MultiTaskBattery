import sys
import os
import datetime
from pathlib import Path
from unittest.mock import MagicMock

os.environ["PSYCHOPY_AUDIO_LIB"] = "sounddevice"
sys.modules['psychopy.sound.backend_ptb'] = MagicMock()

from psychopy import prefs, gui, core
prefs.hardware['audioLib'] = ['sounddevice']

import MultiTaskBattery.experiment_block as exp_block
import constants as const
import MultiTaskBattery.utils as ut
import MultiTaskBattery.task_file as tf

# genr_session.py lives one level up (experiments/genr)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import genr_session as gs


def main(subj_id):
    """ Main experiment function.
    Ensure the constants.py file is updated before running the experiment
    (e.g., experiment name, eye tracker, screen settings, etc.).

    Args:
        subj_id (str): Subject ID
    """
    # Participant info + session timestamp: taken from the radio when started
    # via genr/run.sh, otherwise the participant dialog is shown here.
    session = gs.get_session()
    session_timestamp = session['session_timestamp']

    # Initialize Experiment, explicitly passing the timestamp down
    my_Exp = exp_block.Experiment(const, subj_id=session['subj_id'], session_timestamp=session_timestamp)
    my_Exp.screen.start_screen()
    gs.apply_session(my_Exp, session)

    # Consolidate standard configuration paths using pure Pathlib syntax
    output_base = Path(my_Exp.const.exp_dir) / 'output'
    my_Exp.const.task_dir = output_base / 'task_files'
    const.data_dir = output_base
    
    # This run_dir matches the new subfolder architecture inside experiment_block
    const.run_dir = output_base / my_Exp.subj_id / session_timestamp / 'run_files'
    ut.dircheck(const.run_dir)

    # Experiment Configuration parameters
    tasks = ['finger_sequence', 'n_back', 'demand_grid', 'auditory_narrative', 'affective', 'action_observation', 'movie', 'rest']
    num_runs = gs.NUM_RUNS['fmri']        # set in genr_session.py (also used by the start dialog)
    start_run = gs.start_run_from_env(num_runs)   # > 1 when resuming via the start dialog
    print(f"Runs {start_run}..{num_runs} of {num_runs}")
    
    # Pre-generate task matrix run schedules for this session block.
    # Existing ones are kept, so a resumed session doesn't overwrite the
    # (randomised) task order of runs that were already done.
    for r in range(1, num_runs + 1):
        if (const.run_dir / f'run_{r:02d}.tsv').exists():
            continue
        tfiles = [f'{task}_{r:02d}.tsv' for task in tasks]
        T = tf.make_run_file(tasks, tfiles)
        T.to_csv(const.run_dir / f'run_{r:02d}.tsv', sep='\t', index=False)
        
    
    # Consolidated, dynamic run execution block
    for run_idx in range(start_run, num_runs + 1):
        print(f"\n--- Initializing Imaging Run {run_idx:02d} ---")
        
        # Update experiment tracker settings dynamically
        my_Exp.run_number = run_idx
        my_Exp.run_filename = f'run_{run_idx:02d}.tsv'
        
        # Initialize paths and execute the active multi-task trial list
        my_Exp.init_run_genr()

        # OK dialog (pre-scans done?) -> then run() waits for the first TTL
        gs.wait_for_operator(my_Exp, 'Task', run_idx, num_runs)
        my_Exp.run()

    gs.mark_step_done()
    print("\nExperiment execution cycle complete.")
    return


if __name__ == "__main__":
    main('R')
