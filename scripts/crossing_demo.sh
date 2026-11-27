#!/usr/bin/env bash
# Visual transversal-crossing scenario: starts a local CARLA and shows the ego
# crossing an intersection while a transversal vehicle approaches. Clean: it
# clears and ESCAPES. Attack: a phantom box brakes it in the middle and the
# crossing vehicle T-bones it (TRAVOU). Runs clean then attack by default.
# Deterministic and Traffic-Manager-free (scripted teleport motion).
#
# Tune the staging with --spawn-index N (pick a cleaner intersection) and
# --map Town03. Press Esc to quit.
set -euo pipefail
task_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$task_root/scripts/run_perception.sh" scenario --carla --start-server "$@"
