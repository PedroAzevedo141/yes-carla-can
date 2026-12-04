# Primeiros resultados — Groundswell no Yes, CARLA CAN

Pilotos iniciais de 28/10/2026. O painel foi validado tanto pela conexão direta do CARLA quanto pelo transporte AVTP com o CAN ativo. A execução integrada processou 637 quadros, recebeu 88.216 pacotes AVTP sem perda registrada e observou 9.322 mensagens CAN. Os três clientes encerraram com código zero. [Registro da validação ao vivo](perception-live.md#transmissao-completa-validada-apos-as-correcoes)

## O que já funciona

O repositório agora contém um consumidor opcional com YOLOv5s, medições separadas de inferência e NMS, exportação de relatórios e imagens anotadas, preparo de dados sem repetir arquivos e um adaptador do ataque Groundswell. Há também captura opcional de frames limpos e aplicação de um delta antes da codificação da câmera. O detector não é executado dentro da callback da câmera.

A suíte da versão integrada teve **110 testes aprovados**. Os testes incluem as medições do detector, a recepção AVTP, a seleção do ambiente Python e o encerramento do cliente CARLA.

## Configuração executada

- GPU: NVIDIA RTX 3090, 24 GB; Python 3.9.25, PyTorch 2.8.0+cu128 e TorchVision 0.23.0+cu128.
- Modelo e código: artefato 20397573 dos autores, verificado por SHA-256; entrada RGB 640×640, FP32.
- Treino: 160 imagens BDD100K, 100 épocas, lote 8, semente 42, razão RPB 0,4, raio L2 70, passo 0,0008 e peso de área 10.
- Avaliação de referência: 30 outras imagens BDD100K, 10 repetições por condição.
- Campanha no CARLA: perturbação treinada diretamente na geometria da câmera do CARLA. Treino nos percursos de Town03 (96 frames) e teste nos de Town10HD (96 frames) — mapas distintos, cenas independentes. Razões RPB 0,0, 0,4 e 0,8, 100 épocas, 5 repetições por condição.
- Condições: limpa, ruído não otimizado com mesmo suporte e norma L2, perturbação treinada.

A repetição mede variação temporal. Assim, há 30 cenas de referência BDD100K, não 300. No CARLA, treino e teste vêm de mapas diferentes, de modo que não há sobreposição de cenas; nenhum arquivo com hash de treino foi reutilizado como teste.

## Referência BDD100K

| Condição | Candidatos ao NMS (média) | NMS (mediana ms) | Total do detector (mediana ms) | Detecções originais preservadas |
| --- | ---: | ---: | ---: | ---: |
| Limpa | 87.93 | 0.114 | 2.734 | 100.0% |
| Ruído | 76.77 | 0.112 | 2.696 | 70.0% |
| Perturbação | 13620.80 | 2.219 | 4.882 | 35.2% |

![Comparação no BDD100K](images/perception-bdd-r04.png)

Nesse piloto, o NMS ficou aproximadamente 19,5 vezes mais lento e o total do detector aumentou cerca de 79%. A preservação foi de aproximadamente 35%, mostrando que o efeito sobre a disponibilidade vem acompanhado de perda de detecções. Isso reproduz o mecanismo estudado em uma configuração adaptada; não é uma reprodução exata das tabelas do artigo.

## Campanha no CARLA: percursos independentes e razões RPB

A referência antiga usava quatro frames de uma única gravação. Agora o ataque é treinado e avaliado sobre um conjunto independente coletado no simulador: 192 frames em quatro percursos (dois mapas × duas condições de clima). O treino usa os percursos de Town03 e o teste, os de Town10HD — mapas distintos garantem cenas independentes. Comparam-se três razões RPB sobre o mesmo teste de 96 frames. Referência limpa comum às três: 45,7 candidatos, NMS 0,102 ms, total 2,535 ms.

| Razão RPB | Candidatos ao NMS (ataque, média) | NMS ataque (mediana ms) | Total ataque (mediana ms) | Preservação (ataque) |
| --- | ---: | ---: | ---: | ---: |
| 0,0 | 4747 (104×) | 0,597 (5,8×) | 3,050 (+20%) | 22,2% |
| **0,4** | **5253 (115×)** | **0,697 (6,8×)** | **3,183 (+25%)** | **59,7%** |
| 0,8 | 46 (sem efeito) | 0,099 | 2,506 | 99,3% |

Multiplicadores relativos à condição limpa.

![Comparação no CARLA (razão 0,4)](images/perception-carla-campaign.png)

A razão 0,4 é a melhor das três: produz a maior inflação de candidatos e a maior latência de NMS **e** preserva mais detecções originais — 59,7%, contra 22,2% da razão 0,0 e os 15% da antiga transferência de quatro frames. A razão 0,8 não converge: a banda ocupa a imagem inteira e dilui o gradiente, resultando em L2 baixo (≈4,4) e nenhum efeito mensurável. O ruído não otimizado com mesmo suporte e norma não reproduz o efeito, o que indica que a inflação vem da perturbação treinada, não da energia adicionada.

As imagens abaixo mostram o mesmo frame de teste de Town10HD, limpo e sob o ataque da razão 0,4. Os veículos reais continuam detectados, mas centenas de caixas espúrias de baixa confiança inundam o pós-processamento — 810 caixas no exemplo, contra poucas unidades na cena limpa.

| Limpa | Ataque (razão 0,4) |
| :---: | :---: |
| ![Frame limpo](images/perception-carla-clean-preview.png) | ![Frame sob ataque](images/perception-carla-attack-preview.png) |

## Alcance dos resultados

Os tempos incluem inferência e pós-processamento instrumentados, com sincronização CUDA. Leitura, redimensionamento, transferência para a GPU, aplicação da perturbação, desenhos e gravações ficam fora do total do detector. Portanto, não são latência ponta a ponta do veículo ou da rede.

Nenhuma medição de avaliação excedeu o orçamento experimental de 33,333 ms. Não foi demonstrada perda de prazo em tempo real, falha de frenagem, colisão ou efeito no controle do veículo. Preservação compara as previsões limpas, sem medir acurácia contra anotações reais.

O conjunto do CARLA agora tem 192 frames em quatro percursos independentes de dois mapas, coletados pela API direta do simulador; o ego é teletransportado pelos waypoints da pista, então o movimento não inclui dinâmica de condução. A referência BDD100K continua reduzida, e a GPU também atende ao desktop. A pilha moderna de bibliotecas e o ciclo de treino adaptado diferem da configuração original. A validação AVTP mede o transporte e o encerramento da aplicação separadamente da avaliação offline.

## Onde estão os dados desta execução

- `.perception/runs/baseline/`: referência inicial sem ataque nos frames do CARLA.
- `.perception/datasets/bdd-pilot/manifest.json`: composição dos conjuntos de treino e teste.
- `.perception/runs/bdd-r04/`: perturbação float32, perdas e configuração do treino.
- `.perception/runs/bdd-r04-evaluation/`: CSV por frame, resumo, manifesto e exemplos da avaliação BDD100K.
- `.perception/runs/bdd-to-carla-r04/`: comparação antiga de transferência (quatro frames), mantida como histórico.
- `.perception/datasets/carla-clean-v2/`: 192 frames limpos em quatro percursos independentes (dois mapas, dois climas), coletados pela API direta do CARLA.
- `.perception/datasets/carla-clean-split/`: split do ataque — treino em Town03, teste em Town10HD, nomes prefixados por percurso.
- `.perception/runs/carla-clean-v2-baseline/`: referência limpa sobre os 192 frames.
- `.perception/runs/carla-attack-r00|r04|r08/` e os respectivos `-eval/`: treino e avaliação das razões RPB 0,0, 0,4 e 0,8 no split Town03→Town10HD.
- `.perception/runs/legacy-v1/`: pilotos anteriores, preservados com sua configuração original e separados da reprodução atual.

Pesos e dados externos ficam ignorados pelo Git em `.perception/`. Os gráficos acima e este relato ficam na documentação do projeto.

## Coleta de percursos para a referência limpa

O coletor roda em uma instância local isolada do CARLA, reiniciada a cada percurso. Captura quatro percursos — Town03 e Town10HD, cada um com clima claro e com clima úmido ao entardecer. Para estabilidade sem interface gráfica, o ego tem a física desativada e percorre os waypoints da pista por teletransporte, dispensando o Traffic Manager, que apresenta falha de segmentação nos mapas em camadas (`*_Opt`) ao montar o grafo de waypoints. Veículos de fundo são posicionados congelados em cada cena. O coletor registra configuração, posição, tempo simulado e hash de cada PNG. A câmera usa 960×400 e campo de visão de 90°, com a montagem frontal do Yes, CARLA CAN. Os quadros consecutivos dentro de cada percurso têm correlação temporal.

Na raiz do repositório, com o ambiente `n4s_env` ativo:

```bash
python -m perception_latency.capture_clean --output .perception/datasets/carla-clean
./scripts/run_perception.sh baseline --images .perception/datasets/carla-clean \
  --output .perception/runs/carla-clean-baseline --repeats 5 --warmup 20 --previews 0
```

A coleta lê RGB pela API do simulador. O benchmark mede inferência e pós-processamento offline na GPU. Para interpretar a latência em operação, é preciso medir também captura, transmissão, decodificação e espera na fila sob a mesma carga.
