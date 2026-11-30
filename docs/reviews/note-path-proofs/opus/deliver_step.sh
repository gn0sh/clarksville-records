set -euo pipefail
sum="x  -"
if [ "${sum%% *}" != "$NOTE_LIB_SUM" ]; then
  echo "::error::the staged sender changed after it was staged. Nothing sent."; exit 2
fi
live=()
if [ "$MORNING_NOTE_SEND" = "true" ]; then
  if [ "${GITHUB_EVENT_NAME:-}" != workflow_dispatch ] || [ "${SEND_NOTE:-}" != true ] \
     || [ "${COLLECT:-}" != true ] || [ "${DISPATCH_ACTOR:-}" != gn0sh ] || [ "${TRIGGERING_ACTOR:-}" != gn0sh ]; then
    echo "::error::only a run gn0sh dispatched and triggered with send_note and collect true may send (ADR 0014). Nothing sent."
    exit 2
  fi
  live=(--live)
fi
pc=$(mktemp -d)
echo WOULD-RUN python -I -S -X pycache_prefix="$pc" -c 'import sys; sys.path.insert(0, sys.argv[1]); from sender.__main__ import main; sys.exit(main(sys.argv[2:]))' \
  "$NOTE_LIB/py" deliver --plan "$PLAN" --config "$NOTE_LIB/site.yml" "${live[@]}"

