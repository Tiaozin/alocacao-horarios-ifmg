# Alocação de Horários — IFMG São João Evangelista (GRASP + HiGHS)

Código e resultados do artigo **"Alocação de Horários em um Curso de Sistemas de Informação: GRASP e Programação Linear Inteira com Certificação de Otimalidade"** (SBPO 2026).

O programa gera a grade horária dos períodos ímpares (1º, 3º, 5º e 7º) do curso de Bacharelado em Sistemas de Informação do IFMG – Campus São João Evangelista: 25 disciplinas, 15 professores, 80 aulas semanais, 4 salas e 4 laboratórios.

## O que o código faz

Compara cinco configurações, todas com o mesmo limite de tempo:

| Método | Descrição |
|---|---|
| M1 | Modelo de Programação Linear Inteira resolvido pelo HiGHS |
| M2 | GRASP (construção randomizada + busca local) |
| M3 | Híbrido: o GRASP gera a grade e o HiGHS a recebe como solução inicial (MIP start) |
| M1c, M3c | M1 e M3 com o modelo reforçado por duas desigualdades válidas (Φc ≥ Φc^min e v ≤ u) |

As variantes M1c e M3c são ligadas por `PARAMETROS["rodar_desigualdades"]` (padrão: `True`).

Restrições obrigatórias: conflitos de professor, turma e ambiente; carga de cada disciplina; um bloco por disciplina por dia; restrição de horário de Álgebra Linear.
Preferências (penalidades): blocos de aulas fora do padrão, professor com uma só aula no turno, janelas nas turmas.

## Resultados principais (10 execuções por método)

Todos os métodos chegaram ao ótimo global **Z = 1** (penalidade inevitável da disciplina Álgebra Linear).

| Método | Tempo até a melhor grade | Tempo total |
|---|---|---|
| HiGHS | 9,13 s | 11,42 s |
| GRASP | 1,55 s | 1,55 s |
| GRASP + HiGHS | 1,15 s | 12,53 s |

Nos experimentos com as desigualdades válidas (Seção 5.4 do artigo, executados em outro ambiente: 1 núcleo, Python 3.12.3, highspy 1.16.1), o tempo total médio do híbrido caiu de 7,63 s (M3) para 1,15 s (M3c), e o do HiGHS isolado de 6,88 s (M1) para 2,78 s (M1c). Esses tempos não são comparáveis aos da tabela acima; apenas as razões dentro de cada ambiente são informativas.

Os detalhes e as tabelas completas estão no artigo e em `resultados/`.

## Como executar (Google Colab)

1. Abra um notebook novo no [Google Colab](https://colab.research.google.com).
2. Envie o arquivo `alocacao_horarios.py` (painel de arquivos à esquerda).
3. Rode em uma célula:

```python
!pip install highspy
%run alocacao_horarios.py
```

No topo do arquivo, a variável `MODO` define o tamanho do experimento:
- `"teste"`: 3 execuções de 20 s, para conferir se tudo funciona.
- `"completo"`: 10 execuções de até 300 s para cada método (M1, M2, M3, M1c e M3c), como no artigo. Leva alguns minutos.

Sem o `highspy` instalado, o código roda apenas o GRASP.

## Arquivos gerados

- `resultados_experimentos.csv`: uma linha por execução (Z, penalidades, tempos, gap, status).
- `melhor_grade_*.csv`: a melhor grade de cada método.
- `logs_highs/`: log do solver em cada execução.

## Estrutura do repositório

```
├── README.md
├── LICENSE
├── alocacao_horarios.py        # código completo (instância, GRASP, modelo PLI, experimentos)
```

## Reprodutibilidade

Resultados principais do artigo (Tabelas 1 e 2) obtidos no Google Colab (2 núcleos, 12,7 GB de RAM), com Python 3.13.18 e highspy 1.16.0. O experimento com desigualdades válidas (Seção 5.4) foi executado em outro ambiente (1 núcleo, Python 3.12.3, highspy 1.16.1). As sementes estão fixas no código (`seed_base` e sementes do solver). Os tempos podem variar entre máquinas.

## Observações

- Os professores aparecem anonimizados (P1 a P15).
- A disponibilidade individual dos professores ainda não é considerada.

## Autores

Sebastião Marcos Pereira da Silva e Theo Linhares Mariano — IFMG, Campus São João Evangelista.

## Licença

MIT (ver `LICENSE`).
