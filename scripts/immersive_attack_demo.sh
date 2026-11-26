#!/usr/bin/env bash
# Immersive attack walkthrough: starts a local CARLA, spawns a demo vehicle and
# opens the side-by-side view (CARLA world via a chase camera + the detector eye
# under attack). Toggle the attack with Space; press M to switch between
# autopilot and manual driving (WASD / arrow keys, Shift = reverse).
set -euo pipefail
task_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
delta="${DELTA:-$task_root/.perception/runs/carla-attack-r04/delta.npy}"
if [[ ! -f "$delta" ]]; then
  echo "Delta nao encontrado: $delta" >&2
  echo "Treine o ataque (carla-attack-r04) ou aponte DELTA=/caminho/para/delta.npy" >&2
  exit 1
fi
exec "$task_root/scripts/run_perception.sh" live \
  --source carla --start-server --spawn-demo --immersive \
  --delta "$delta" "$@"
