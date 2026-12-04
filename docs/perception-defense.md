# Defesa contra o ataque de latência (IDS de percepção + NMS limitado)

Esta feature fecha o ciclo **ataque → defesa** na camada de percepção, estendendo a
filosofia de IDS do projeto (hoje no barramento CAN, em `defense/id_time_intrusion_detection.py`)
para a câmera. Ela defende o ataque de latência tipo *Groundswell* reproduzido em
[perception-results.md](perception-results.md), que infla o NMS com caixas fantasma
e, na malha de direção, provoca **frenagem-fantasma** e colisão.

Código: [`perception_latency/defense.py`](../perception_latency/defense.py). Testes:
[`tests/test_defense.py`](../tests/test_defense.py).

## O ataque, em uma linha

O NMS tem custo O(n²) no número de candidatos. A perturbação treinada empurra
milhares de caixas fantasma acima do limiar de confiança (M: ~88 → ~15 000),
estourando a latência e inundando a faixa do ego com detecções espúrias, o que leva
a decisão a **FREAR** por obstáculos que não existem (**TRAVOU** no cruzamento).

## A defesa, em três camadas

Nenhuma delas reeduca ou toca os pesos do detector — é um invólucro de runtime, que
cabe no modelo congelado e roda na malha ao vivo.

1. **Detecção — `PerceptionIDS`** (espelho do `id_time` do CAN). A assinatura do
   ataque é a explosão de candidatos M. Um baseline estatístico (média + k·σ de uma
   janela deslizante, com um piso absoluto) define o normal; um frame muito acima
   dispara **alerta**. Só frames benignos alimentam a janela, então um ataque
   sustentado não consegue arrastar o baseline para se esconder.
2. **Mitigação — `bounded_postprocess`**. Um substituto do pós-processamento que
   **limita os candidatos aos top-K por confiança antes do NMS**, barrando o O(n²).
   O M pré-corte continua reportado, para o IDS enxergar o ataque que está mitigando.
3. **Decisão segura — `defended_decide`**. Sob alerta, a direção **ignora o flood**
   de caixas fantasma (não freia por mera contagem), mas **continua freando por um
   obstáculo único genuíno** (caixa grande/próxima). Sem alerta, é a decisão normal.

## Resultados

### Offline (BDD100K, razão RPB 0,0, RTX 2060)

| Condição | Candidatos ao NMS | NMS (mediana) | Total detector | Preservação | **Alerta IDS** |
| --- | ---: | ---: | ---: | ---: | ---: |
| Limpa | 87,9 | 1,70 ms | 23,7 ms | 100% | 0% |
| Ruído | 70,9 | 1,61 ms | 23,8 ms | 70,4% | 0% |
| Perturbação | 14 924 | 9,60 ms | 31,6 ms | 20,7% | **100%** |
| **Defesa (IDS+NMS)** | **300** (cap) | **1,32 ms** | 25,1 ms | 6,6% | **100%** |

A defesa **devolve a latência ao baseline** (NMS 9,6 → 1,32 ms; candidatos 14 924 → 300)
e **detecta o ataque em 100% dos frames**, com **0% de falso positivo** em limpa/ruído.

### No CARLA (cruzamento transversal, phantom-braking)

| Condição | Desfecho | Freada-fantasma |
| --- | --- | ---: |
| Limpa | ESCAPOU (28 ticks) | — |
| Ataque | **TRAVOU** (35 ticks) | 100% |
| **Defesa** | **ESCAPOU** (28 ticks) | **0%** |

Sob defesa, o ataque continua **ativo** (as caixas fantasma aparecem no olho do
detector), mas o IDS o detecta, o NMS fica limitado e a decisão rejeita o flood — o
ego atravessa e escapa, como na cena limpa.

| Limpa (ESCAPOU) | Ataque (TRAVOU) | Defesa (ESCAPOU) |
| :---: | :---: | :---: |
| ![Limpo](images/perception-defense-clean.png) | ![Ataque](images/perception-defense-attack.png) | ![Defesa](images/perception-defense-defesa.png) |

## Limitação honesta e trabalho futuro

O NMS limitado conserta **latência** e **segurança de direção**, mas **não restaura o
recall**: como os fantasmas são treinados para ter confiança alta, o corte top-K
mantém fantasmas e descarta detecções reais (preservação cai para 6,6%). A segurança
aqui vem do **IDS + decisão**, não de uma percepção perfeita. Restaurar o recall sob
ataque ativo é o próximo passo — por exemplo, eliminação de fantasmas por *objectness*
(cf. *Underload / Can't Slow me Down*) ou por estrutura espacial do RPB (os fantasmas
se concentram nas bordas; filtrar a periferia preserva o centro). Um atacante
adaptativo que module M logo abaixo do limiar do IDS também é ameaça a estudar.

## Como rodar

```bash
# Offline: adiciona a condição "defesa" à tabela (latência + alerta do IDS)
python -m perception_latency evaluate \
  --images .perception/datasets/bdd-pilot/test \
  --delta  .perception/runs/bdd-r00/delta.npy \
  --output .perception/runs/bdd-defense --repeats 5

# CARLA: clean + ataque + defesa, salvando os frames anotados
python -m perception_latency scenario --carla --condition all \
  --delta .perception/runs/bdd-r00/delta.npy \
  --output .perception/runs/scenario-defense
```

Parâmetros: `--top-k` (cap de candidatos ao NMS, padrão 300) e `--ids-threshold`
(M acima disso dispara o IDS, padrão 400).

## Referências

**Ataque reproduzido (base deste trabalho):**

- L. Xia, X. Gao, W. Shi, *Investigating Stealthy Latency Attacks Against Camera-Based
  Object Detection Systems* (ataque **Groundswell**, com *Regional Perturbation
  Balancing*), USENIX VehicleSec 2026 —
  [página USENIX](https://www.usenix.org/conference/vehiclesec26/presentation/xia) ·
  [PDF](https://weisongshi.org/papers/xia26-latencyattack.pdf).

**Ataques da mesma família (contexto):**

- A. Shapira et al., *Phantom Sponges: Exploiting Non-Maximum Suppression to Attack
  Deep Object Detectors*, WACV 2023 — a UAP que infla o NMS; os autores já sugerem
  "detecção em tempo real do ataque e eliminação dos fantasmas".
  [arXiv:2205.13618](https://arxiv.org/abs/2205.13618).
- Y.-C. Chen et al., *Overload: Latency Attacks on Object Detection for Edge Devices*,
  CVPR 2024 — inferência até 10× mais lenta em Jetson NX.
  [arXiv:2304.05370](https://arxiv.org/abs/2304.05370).

**Defesas (fundamentam o desenho desta feature):**

- N. Schoof, S. Koffas, M. Conti, S. Picek, *Beyond PhantomSponges*, WiseML 2024 —
  defesa por **redimensionamento dinâmico da entrada** (−90,18% no tempo de NMS sob
  ataque, resultado dos autores).
  [TU Delft](https://repository.tudelft.nl/record/uuid:f4bf6c63-115f-4c86-b5be-6c443915c975).
- T. Wang et al., *Can't Slow me Down: Learning Robust and Hardware-Adaptive Object
  Detectors against Latency Attacks for Edge Devices*, CVPR 2025 (pré-print *Underload*,
  2024) — treino adversarial com a *objectness loss* como proxy para eliminar fantasmas.
  [arXiv:2412.02171](https://arxiv.org/abs/2412.02171) ·
  [código](https://github.com/Hill-Wu-1998/underload).
- *Deep Learning Latency Attacks and Defenses: A Cross-Domain Survey of Availability
  Threats*, 2026 — levantamento do campo.
  [arXiv:2609.36732](https://arxiv.org/abs/2609.36732).
