# YES, CARLA CAN — demo do ataque de latência e da defesa

Pasta self-contained para apresentar o trabalho: um único script (`yes-carla-can-demo.sh`)
roda a instalação, o ataque, a defesa, o cenário limpo e o modo ao vivo (dirigir no CARLA).
Feito para **Linux** (nativo com GPU é o ideal; funciona no WSL2, porém lento).

O script acha a raiz do repositório sozinho, então pode rodar de qualquer lugar. Os exemplos
abaixo assumem que você está na raiz do repo.

---

## 0. Pré-requisitos

- Python 3.9 (o projeto usa o ambiente `n4s_env`). **Ative antes de rodar:**
  ```bash
  conda activate n4s_env
  ```
- GPU NVIDIA recomendada (o CARLA roda em Vulkan no Linux nativo).
- Espaço em disco: ~15 GB (servidor CARLA 0.9.15 + artefato do ataque).

---

## 1. Instalação

Baixa dependências Python, o artefato do ataque (YOLOv5s + BDD100K, ~683 MB, hash fixo) e o
servidor CARLA 0.9.15, e faz uma checagem final do ambiente:

```bash
./demo/yes-carla-can-demo.sh install
```

No fim, se ainda não houver uma perturbação treinada (`delta.npy`), treine uma:

```bash
./demo/yes-carla-can-demo.sh train
```

> O `install` também imprime as libs de sistema do CARLA (precisam de `sudo`, variam por distro).

---

## 2. Rodar o ataque  →  esperado **TRAVOU**

Ataque de latência no cenário de travessia. A freada-fantasma trava o carro no cruzamento:

```bash
./demo/yes-carla-can-demo.sh attack
```

Saída (desfecho em JSON + `crossing-attack.png`) em `.perception/runs/demo/attack`.

---

## 3. Rodar a defesa  →  esperado **ESCAPOU**

IDS de percepção + NMS limitado. Mesmo ataque, mas o carro volta a escapar (0% fantasma):

```bash
./demo/yes-carla-can-demo.sh defense
```

Saída em `.perception/runs/demo/defesa`.

---

## 4. Rodar o cenário limpo  →  esperado **ESCAPOU**

Linha de base sem ataque, pra referência:

```bash
./demo/yes-carla-can-demo.sh clean
```

Saída em `.perception/runs/demo/clean`.

> Atalho: `./demo/yes-carla-can-demo.sh all` roda as três cenas de uma vez e salva
> `crossing-clean.png`, `crossing-attack.png` e `crossing-defesa.png` em `.perception/runs/demo/all`.

---

## 5. Tempo real — dirigir no CARLA e ligar/desligar o ataque

Abre a janela imersiva do CARLA (mundo 3D + o "olho" do detector). O script reinicia o
servidor do zero antes de abrir, porque o modo imersivo precisa de um mundo assíncrono e limpo:

```bash
./demo/yes-carla-can-demo.sh realtime
```

Controles:

| Tecla | Ação |
|---|---|
| `W A S D` / setas | dirigir |
| `Shift` | ré |
| `Espaço` | liga / desliga o ataque |
| `C` / `V` / `N` | limpa / ataque / ruído |
| `M` | autopilot ↔ manual |
| `P` | salvar foto |
| `Esc` | sair |

> **No WSL2** o render é lento (~segundos por frame, sem Vulkan por hardware) e a janela WSLg
> pode receber um evento de fechar espúrio. Para dirigir fluido, use um **Linux nativo com GPU
> e display**. No WSL, prefira o vídeo das cenas (seção 2–4) para a apresentação.

---

## Outros comandos

```bash
./demo/yes-carla-can-demo.sh server          # só sobe o servidor CARLA em background
./demo/yes-carla-can-demo.sh restart-server  # reinicia o servidor do zero
./demo/yes-carla-can-demo.sh help            # ajuda
```

---

## Configuração (variáveis de ambiente opcionais)

Todas têm padrão sensato; exporte antes do comando para sobrescrever:

| Variável | O que é | Padrão |
|---|---|---|
| `PERCEPTION_PYTHON` | python do ambiente (Python 3.9 do `n4s_env`) | `python` |
| `DELTA` | perturbação treinada (`.npy`) | `.perception/runs/bdd-r00/delta.npy` |
| `CARLA_DIR` | pasta do servidor CARLA 0.9.15 | `./carla-0-9-15` |
| `PORT` | porta RPC do CARLA | `2000` |
| `OUT` | pasta de saída | `.perception/runs/demo` |

Exemplo:

```bash
DELTA=/caminho/para/outro/delta.npy PORT=3000 ./demo/yes-carla-can-demo.sh attack
```

---

## Problemas comuns

- **`delta não encontrado`** → rode `./demo/yes-carla-can-demo.sh train`, ou aponte
  `DELTA=/caminho/para/delta.npy`.
- **`CARLA não encontrado`** → rode `./demo/yes-carla-can-demo.sh install` (ou defina `CARLA_DIR`).
- **Servidor não sobe** → veja o log em `/tmp/carla_server.log`.
- **`realtime` fecha na hora (WSL)** → é o WSLg; use Linux nativo com GPU/display.

> Este é o mesmo runner que vive em `scripts/yes-carla-can-demo.sh`; esta pasta só o reúne
> com o passo a passo para a apresentação.
