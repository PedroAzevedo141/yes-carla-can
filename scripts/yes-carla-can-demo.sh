#!/usr/bin/env bash
#
# yes-carla-can-demo.sh - ponto unico de entrada para o ataque de latencia e a
# defesa de percepcao do Yes, CARLA CAN. Feito para Linux.
#
# Rode a partir de qualquer lugar (o script acha a raiz do repo sozinho):
#
#   ./scripts/yes-carla-can-demo.sh install     # 1. ambiente + artefato + CARLA
#   ./scripts/yes-carla-can-demo.sh attack      # 2. ataque de latencia   -> TRAVOU
#   ./scripts/yes-carla-can-demo.sh defense     # 3. IDS + NMS limitado    -> ESCAPOU
#   ./scripts/yes-carla-can-demo.sh clean       # 4. cenario limpo         -> ESCAPOU
#   ./scripts/yes-carla-can-demo.sh realtime    # 5. dirigir e ligar/desligar o ataque ao vivo
#   ./scripts/yes-carla-can-demo.sh all         # as tres cenas, salva crossing-*.png
#
# Variaveis que voce pode exportar antes (todas tem padrao sensato):
#   PERCEPTION_PYTHON  python do ambiente (Python 3.9 do n4s_env)   [padrao: python]
#   DELTA              perturbacao treinada (.npy)  [padrao: .perception/runs/bdd-r00/delta.npy]
#   CARLA_DIR          pasta do servidor CARLA 0.9.15               [padrao: ./carla-0-9-15]
#   PORT               porta RPC do CARLA                           [padrao: 2000]
#   OUT                pasta de saida                               [padrao: .perception/runs/demo]
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PERCEPTION_PYTHON:-python}"
DELTA="${DELTA:-$ROOT/.perception/runs/bdd-r00/delta.npy}"
CARLA_DIR="${CARLA_DIR:-$ROOT/carla-0-9-15}"
PORT="${PORT:-2000}"
OUT="${OUT:-$ROOT/.perception/runs/demo}"
CARLA_URL="${CARLA_URL:-https://carla-releases.s3.us-east-005.backblazeb2.com/Linux/CARLA_0.9.15.tar.gz}"

say(){ printf '\n\033[1;36m==>\033[0m %s\n' "$*"; }
die(){ printf '\n\033[1;31mERRO:\033[0m %s\n' "$*" >&2; exit 1; }
is_wsl(){ grep -qi microsoft /proc/version 2>/dev/null; }

port_busy(){ ss -ltn 2>/dev/null | grep -q ":$PORT "; }

need_delta(){
  [ -f "$DELTA" ] || die "delta nao encontrado: $DELTA
  -> rode '$0 train' para treinar um, ou aponte DELTA=/caminho/para/delta.npy"
}

ensure_server(){
  if port_busy; then say "Servidor CARLA ja ativo na porta $PORT"; return; fi
  [ -x "$CARLA_DIR/CarlaUE4.sh" ] || die "CARLA nao encontrado em $CARLA_DIR (rode '$0 install')"
  say "Subindo o servidor CARLA na porta $PORT (log em /tmp/carla_server.log)..."
  if is_wsl; then
    # WSL2: sem Vulkan por hardware; Mesa d3d12 da OpenGL na GPU.
    ( cd "$CARLA_DIR" && GALLIUM_DRIVER=d3d12 LD_LIBRARY_PATH=/usr/lib/wsl/lib \
        ./CarlaUE4.sh -opengl -RenderOffScreen -quality-level=Low -nosound \
        -carla-rpc-port="$PORT" >/tmp/carla_server.log 2>&1 & )
  else
    # Linux nativo com GPU: Vulkan e o padrao.
    ( cd "$CARLA_DIR" && ./CarlaUE4.sh -RenderOffScreen -quality-level=Low -nosound \
        -carla-rpc-port="$PORT" >/tmp/carla_server.log 2>&1 & )
  fi
  for _ in $(seq 1 60); do
    if port_busy; then say "Servidor pronto."; sleep 3; return; fi
    sleep 2
  done
  die "Servidor nao subiu em 120s; veja /tmp/carla_server.log"
}

# O modo imersivo (live) exige um mundo ASSINCRONO e limpo. Um servidor reusado
# das rodadas de cenario pode recusar com "0 imagens validas"; reinicie do zero.
restart_server(){
  say "Reiniciando o servidor CARLA do zero (estado limpo e assincrono)..."
  pkill -f CarlaUE4 2>/dev/null || true
  sleep 4
  ensure_server
}

# No WSL, uma janela WSLg recebe eventos QUIT espurios: renderiza offscreen e
# salva os PNGs. No Linux nativo, mostra a janela de verdade.
scenario_display(){ if is_wsl; then export SDL_VIDEODRIVER=dummy; fi; }

run_scenario(){
  local cond="$1"; shift
  ensure_server
  scenario_display
  "$PYTHON" -m perception_latency scenario --carla --condition "$cond" \
    --delta "$DELTA" --host 127.0.0.1 --port "$PORT" --carla-dir "$CARLA_DIR" \
    --output "$OUT/$cond" "$@"
  say "Saida (desfecho JSON + crossing-$cond.png) em: $OUT/$cond"
}

cmd="${1:-help}"; [ $# -gt 0 ] && shift || true

case "$cmd" in
  install)
    say "1/4  Dependencias Python  (ative o Python 3.9 antes, ex.: conda activate n4s_env)"
    "$PYTHON" --version
    "$PYTHON" -m pip install -r requirements-perception.txt
    "$PYTHON" -m pip install "carla==0.9.15"

    say "2/4  Artefato Groundswell  (YOLOv5s + BDD100K, ~683 MB, hash fixo)"
    if [ -d "$ROOT/.perception/artifacts/RPBAttack" ]; then
      echo "   ja existe, pulando."
    else
      "$PYTHON" scripts/fetch_groundswell.py
    fi

    say "3/4  Servidor CARLA 0.9.15"
    if [ -x "$CARLA_DIR/CarlaUE4.sh" ]; then
      echo "   ja existe em $CARLA_DIR, pulando."
    else
      mkdir -p "$CARLA_DIR"
      tmp="$(mktemp -d)"
      say "   baixando $CARLA_URL ..."
      curl -L --fail -o "$tmp/carla.tar.gz" "$CARLA_URL" \
        || die "download do CARLA falhou; defina CARLA_URL para um espelho valido"
      tar -xzf "$tmp/carla.tar.gz" -C "$CARLA_DIR"
      rm -rf "$tmp"
    fi

    say "4/4  Libs de sistema do CARLA (opcional, requer sudo; varia por distro)"
    echo '   sudo apt-get install -y libomp5 libvulkan1 libsdl2-2.0-0 libtiff6 libjpeg-turbo8 fonts-liberation'
    echo '   (Ubuntu antigo: troque libtiff6 por libtiff5.)'

    say "Checagem final do ambiente:"
    "$PYTHON" -m perception_latency doctor --load-model || true
    echo
    echo "Pronto. Se ainda nao houver um delta treinado em $DELTA, rode: $0 train"
    ;;

  train)
    # Treina a perturbacao (razao RPB 0.0) e salva delta.npy em OUT.
    # IMAGES = conjunto de treino (imagens BDD do artefato, preparadas com 'split').
    IMAGES="${IMAGES:-$ROOT/.perception/datasets/bdd-pilot/train}"
    RATIO="${RATIO:-0.0}"
    OUTT="${OUT_TRAIN:-$ROOT/.perception/runs/bdd-r00}"
    [ -d "$IMAGES" ] || die "IMAGES nao existe: $IMAGES
  -> prepare o conjunto com o subcomando 'split' a partir das imagens BDD em .perception/artifacts/RPBAttack,
     ou exporte IMAGES=/caminho/para/imagens/de/treino"
    say "Treinando delta (ratio $RATIO) -> $OUTT/delta.npy  (100 epocas, leva um tempo)"
    "$PYTHON" -m perception_latency train --images "$IMAGES" --output "$OUTT" --ratio "$RATIO" "$@"
    echo "Delta em: $OUTT/delta.npy  (use DELTA=$OUTT/delta.npy nos outros comandos)"
    ;;

  clean)
    say "4) CENARIO LIMPO (sem ataque)  ->  esperado ESCAPOU"
    run_scenario clean "$@"
    ;;

  attack)
    need_delta
    say "2) ATAQUE DE LATENCIA  ->  esperado TRAVOU (freada-fantasma 100%)"
    run_scenario attack "$@"
    ;;

  defense|defesa)
    need_delta
    say "3) DEFESA: Perception IDS + NMS limitado  ->  esperado ESCAPOU (0% fantasma)"
    run_scenario defesa "$@"
    ;;

  all)
    need_delta
    say "As tres cenas (clean + attack + defesa). Salva crossing-*.png em $OUT/all"
    ensure_server
    scenario_display
    "$PYTHON" -m perception_latency scenario --carla --condition all \
      --delta "$DELTA" --host 127.0.0.1 --port "$PORT" --carla-dir "$CARLA_DIR" \
      --output "$OUT/all" "$@"
    say "Saida em: $OUT/all  (crossing-clean.png, crossing-attack.png, crossing-defesa.png)"
    ;;

  realtime|live)
    need_delta
    is_wsl && echo "AVISO: no WSL o render e lento (~segundos/frame) e a janela WSLg pode receber QUIT; o ideal e Linux nativo com GPU/display."
    [ -n "${DISPLAY:-}" ] || echo "AVISO: DISPLAY vazio; o modo imersivo precisa de um ambiente grafico."
    say "5) TEMPO REAL - janela imersiva do CARLA (mundo 3D + olho do detector)"
    cat <<'KEYS'
   Controles:
     WASD / setas : dirigir            Shift : re
     Espaco       : liga/desliga ataque
     C / V / N    : limpa / ataque / ruido
     M            : autopilot <-> manual
     P            : salvar foto         Esc : sair
KEYS
    restart_server
    "$PYTHON" -m perception_latency live --source carla --immersive --spawn-demo \
      --delta "$DELTA" --host 127.0.0.1 --port "$PORT" --carla-dir "$CARLA_DIR" "$@"
    ;;

  server)
    ensure_server
    say "Servidor rodando na porta $PORT. Ctrl+C aqui NAO o derruba (ele esta em background)."
    ;;

  restart-server|restart)
    restart_server
    say "Servidor reiniciado do zero na porta $PORT."
    ;;

  help|--help|-h|*)
    sed -n '3,33p' "$0" | sed 's/^# \{0,1\}//'
    ;;
esac
