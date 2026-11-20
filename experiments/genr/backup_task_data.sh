#!/usr/bin/env bash
# backup_task_data.sh - back up a folder from SOURCE (this machine) to DEST over SSH
# with rsync, keeping old versions of anything that gets overwritten or deleted.
#
# Run this ON SOURCE.
#
# Usage:
#   ./backup_task_data.sh [options] SOURCE_DIR DEST_DIR
#
#   SOURCE_DIR  folder on SOURCE; its *contents* are synced into DEST_DIR
#   DEST_DIR    folder on DEST (created if missing). '~/...' means DEST's home.
#
# Safety net (always on):
#   Before a file on DEST is overwritten (or deleted with -d), the old copy is
#   moved to DEST_DIR_versions/<date_time>/ next to DEST_DIR, same subfolders.
#   e.g. DEST ~/backup/project  ->  old copies in ~/backup/project_versions/
#
# Options:
#   -H HOST     SSH host for DEST (default: dest, the ~/.ssh/config alias;
#               user@ip also works)
#   -n          dry run: list what would change, copy nothing
#   -d          mirror: files deleted on SOURCE are also removed from DEST
#               (they still go to the versions folder first)
#   -y          don't ask for confirmation when using -d
#   -x PATTERN  exclude a pattern (repeatable), e.g. -x '*.tmp' -x '.git/'
#   -k DAYS     after syncing, remove version folders older than DAYS days
#               (default: keep all versions forever)
#   -l FILE     log file (default: ~/rsync_logs/<folder>_<timestamp>.log)
#   -h          show this help
#
# Examples:
#   ./backup_task_data.sh -n ~/data/project ~/backup/project       # preview first
#   ./backup_task_data.sh ~/data/project ~/backup/project          # back up
#   ./backup_task_data.sh -d -k 90 ~/data/project /mnt/big/project # mirror, keep 90 days of versions

set -euo pipefail

# ---- defaults ---------------------------------------------------------------
DEST_HOST="dest"
DRY_RUN=0
DELETE=0
ASSUME_YES=0
KEEP_DAYS=""
EXCLUDES=()
LOG_FILE=""
TS=$(date +%Y-%m-%d_%H%M%S)

usage() { sed -n '2,36p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
die()   { echo "ERROR: $*" >&2; exit 1; }
step()  { printf '\n[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
q()     { printf '%q' "$1"; }   # quote a path for a remote shell command

# ---- arguments --------------------------------------------------------------
while getopts ":H:ndyx:k:l:h" opt; do
  case $opt in
    H) DEST_HOST=$OPTARG ;;
    n) DRY_RUN=1 ;;
    d) DELETE=1 ;;
    y) ASSUME_YES=1 ;;
    x) EXCLUDES+=("--exclude=$OPTARG") ;;
    k) KEEP_DAYS=$OPTARG ;;
    l) LOG_FILE=$OPTARG ;;
    h) usage 0 ;;
    :) echo "Option -$OPTARG needs a value" >&2; usage 1 ;;
    \?) echo "Unknown option -$OPTARG" >&2; usage 1 ;;
  esac
done
shift $((OPTIND - 1))
[[ $# -eq 2 ]] || usage 1
[[ -z $KEEP_DAYS || $KEEP_DAYS =~ ^[1-9][0-9]*$ ]] || die "-k needs a whole number of days (1 or more)"

[[ -d $1 ]] || die "source folder not found on SOURCE: $1"
SRC=$(realpath -- "$1")
DEST_DIR=$2
# '~/x' -> 'x': a relative remote path is relative to DEST's home directory
[[ $DEST_DIR == "~/"* ]] && DEST_DIR=${DEST_DIR#\~/}
DEST_DIR=${DEST_DIR%/}
case $DEST_DIR in
  ""|"~"|"."|"/") die "DEST_DIR must be a specific folder, not '$2'" ;;
esac

# versions live next to DEST_DIR, never inside it (so -d can't touch them)
DEST_BASE=$(basename -- "$DEST_DIR")
VERS_DIR="${DEST_DIR}_versions"                 # for ssh commands
BACKUP_DIR="../${DEST_BASE}_versions/$TS"       # for rsync (relative to DEST_DIR)

NAME=$(basename -- "$SRC")
if [[ -z $LOG_FILE ]]; then
  mkdir -p "$HOME/rsync_logs"
  LOG_FILE="$HOME/rsync_logs/${NAME}_${TS}.log"
fi

command -v rsync >/dev/null || die "rsync is not installed on SOURCE (sudo apt install rsync)"

TOTAL_STEPS=4
[[ -n $KEEP_DAYS ]] && TOTAL_STEPS=5

# ---- [1] check DEST ---------------------------------------------------------
step "[1/$TOTAL_STEPS] Checking connection to DEST ($DEST_HOST)..."
ssh -o BatchMode=yes -o ConnectTimeout=10 "$DEST_HOST" true 2>/dev/null \
  || die "can't log in to '$DEST_HOST' with your SSH key (test with: ssh $DEST_HOST)"
ssh "$DEST_HOST" 'command -v rsync >/dev/null' \
  || die "rsync is not installed on DEST (on DEST: sudo apt install rsync)"
echo "      OK - key login works, rsync present on DEST"

# ---- [2] size up SOURCE -----------------------------------------------------
step "[2/$TOTAL_STEPS] Measuring SOURCE folder..."
SIZE=$(du -sh -- "$SRC" 2>/dev/null | cut -f1)
NFILES=$(find "$SRC" -type f 2>/dev/null | wc -l)
echo "      SOURCE   : $SRC  ($SIZE, $NFILES files)"
echo "      DEST     : $DEST_HOST:$DEST_DIR"
echo "      Versions : $DEST_HOST:$VERS_DIR/$TS  (old copies of changed/deleted files)"
echo "      Log      : $LOG_FILE"
(( DRY_RUN )) && echo "      Mode     : DRY RUN (nothing will be copied or moved)"
(( DELETE ))  && echo "      Mode     : MIRROR (files gone from SOURCE are moved off DEST into Versions)"
[[ -n $KEEP_DAYS ]] && echo "      Cleanup  : version folders older than $KEEP_DAYS days will be removed"

if (( DELETE && ! DRY_RUN && ! ASSUME_YES )) && [[ -t 0 ]]; then
  echo
  read -r -p "      -d removes extra files from $DEST_HOST:$DEST_DIR (kept in Versions). Type 'yes' to continue: " ans
  [[ $ans == yes ]] || die "aborted (tip: run with -n first to preview)"
fi

# ---- [3] prepare DEST folder ------------------------------------------------
step "[3/$TOTAL_STEPS] Preparing DEST folder..."
if (( DRY_RUN )); then
  echo "      (dry run - not creating anything)"
else
  ssh "$DEST_HOST" "mkdir -p -- $(q "$DEST_DIR") $(q "$VERS_DIR")" \
    || die "could not create $DEST_DIR on DEST"
  echo "      OK"
fi

# ---- [4] sync ---------------------------------------------------------------
step "[4/$TOTAL_STEPS] Syncing..."
RSYNC_OPTS=(
  -a                    # archive: recurse, keep permissions, times, symlinks
  -h                    # human-readable sizes
  -s                    # protect paths with spaces/special characters
  --backup              # never lose a file on DEST: move the old copy aside...
  --backup-dir="$BACKUP_DIR"   # ...into DEST_DIR_versions/<timestamp>/
  --partial             # keep partly sent files, so a rerun resumes big files
  --no-inc-recursive    # scan everything first, so the % below is accurate
  --info=progress2      # one overall progress line: bytes, %, speed, ETA
  --stats
  --log-file="$LOG_FILE"
  "${EXCLUDES[@]}"
)
(( DRY_RUN )) && RSYNC_OPTS+=(--dry-run --itemize-changes)
(( DELETE ))  && RSYNC_OPTS+=(--delete)

SECONDS=0
set +e
rsync "${RSYNC_OPTS[@]}" -- "$SRC/" "$DEST_HOST:$DEST_DIR/"
rc=$?
set -e
ELAPSED=$(printf '%02d:%02d:%02d' $((SECONDS/3600)) $((SECONDS%3600/60)) $((SECONDS%60)))

if (( rc != 0 && rc != 24 )); then
  echo
  echo "FAILED after $ELAPSED (rsync exit code $rc). Details in $LOG_FILE" >&2
  echo "Anything already replaced on DEST is in $DEST_HOST:$VERS_DIR/$TS" >&2
  exit "$rc"
fi

# ---- [5] optional cleanup of old versions -----------------------------------
if [[ -n $KEEP_DAYS ]]; then
  step "[5/$TOTAL_STEPS] Removing version folders older than $KEEP_DAYS days..."
  # only touches dated folders (20YY-...) directly inside the versions folder
  FIND_OLD="find $(q "$VERS_DIR") -mindepth 1 -maxdepth 1 -type d -name '20[0-9][0-9]-*' -mtime +$KEEP_DAYS"
  if (( DRY_RUN )); then
    ssh "$DEST_HOST" "[ -d $(q "$VERS_DIR") ] && $FIND_OLD -print" | sed 's/^/      would remove: /' || true
  else
    ssh "$DEST_HOST" "[ -d $(q "$VERS_DIR") ] && $FIND_OLD -print -exec rm -rf {} +" | sed 's/^/      removed: /' || true
  fi
fi

# ---- summary ----------------------------------------------------------------
echo
(( rc == 24 )) && echo "Note: some files disappeared on SOURCE during the sync (rsync code 24) - usually harmless."
if (( DRY_RUN )); then
  echo "DRY RUN finished in $ELAPSED - nothing was changed."
else
  NVERS=$(ssh "$DEST_HOST" "[ -d $(q "$VERS_DIR/$TS") ] && find $(q "$VERS_DIR/$TS") -type f | wc -l || echo 0")
  echo "DONE in $ELAPSED - $SRC -> $DEST_HOST:$DEST_DIR"
  if (( NVERS > 0 )); then
    echo "$NVERS old file(s) from DEST were saved in $DEST_HOST:$VERS_DIR/$TS"
  else
    echo "Nothing on DEST was overwritten or removed."
  fi
fi
echo "Log: $LOG_FILE"
