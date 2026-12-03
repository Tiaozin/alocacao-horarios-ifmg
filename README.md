# Alocação de Horários — IFMG São João Evangelista (GRASP + HiGHS)

Código e resultados do artigo **"Alocação de Horários em um Curso de Sistemas de Informação: Uma Abordagem Híbrida com GRASP e Programação Linear Inteira"** (SBPO 2026).

O programa gera a grade horária dos períodos ímpares (1º, 3º, 5º e 7º) do curso de Bacharelado em Sistemas de Informação do IFMG – Campus São João Evangelista: 25 disciplinas, 15 professores, 80 aulas semanais, 4 salas e 4 laboratórios.

## O que o código faz

Compara três métodos, todos com o mesmo limite de tempo:

| Método | Descrição |
|---|---|
| M1 | Modelo de Programação Linear Inteira resolvido pelo HiGHS |
| M2 | GRASP (construção randomizada + busca local) |
| M3 | Híbrido: o GRASP gera a grade e o HiGHS a recebe como solução inicial (MIP start) |

Restrições obrigatórias: conflitos de professor, turma e ambiente; carga de cada disciplina; um bloco por disciplina por dia; restrição de horário de Álgebra Linear.
Preferências (penalidades): blocos de aulas fora do padrão, professor com uma só aula no turno, janelas nas turmas.

## Resultados principais (10 execuções por método)

Todos os métodos chegaram ao ótimo global **Z = 1** (penalidade inevitável da disciplina Álgebra Linear).

| Método | Tempo até a melhor grade | Tempo total |
|---|---|---|
| HiGHS | 9,13 s | 11,42 s |
| GRASP | 1,55 s | 1,55 s |
| GRASP + HiGHS | 1,15 s | 12,53 s |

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
- `"completo"`: 10 execuções de até 300 s, como no artigo.

Sem o `highspy` instalado, o código roda apenas o GRASP.

## Arquivos gerados

- `resultados_experimentos.csv`: uma linha por execução (Z, penalidades, tempos, gap, status).
- `melhor_grade_*.csv`: a melhor grade de cada método.
- `logs_highs/`: log do solver em cada execução.

## Estrutura do repositório

```
├── README.md
├── LICENSE
├── requirements.txt
├── alocacao_horarios.py        # código completo (instância, GRASP, modelo PLI, experimentos)
├── resultados/                 # saídas da execução usada no artigo
│   ├── resultados_experimentos.csv
│   ├── melhor_grade_*.csv
│   └── logs_highs/
└── artigo/
    └── artigo_sbpo2026.tex
```

## Reprodutibilidade

Resultados do artigo obtidos no Google Colab (2 núcleos, 12,7 GB de RAM), com Python 3.13.18 e highspy 1.16.0. As sementes estão fixas no código (`seed_base` e sementes do solver). Os tempos podem variar um pouco entre máquinas.

## Observações

- Os professores aparecem anonimizados (P1 a P15).
- A disponibilidade individual dos professores ainda não é considerada.

## Autores

Sebastião Marcos Pereira da Silva e Theo Linhares Mariano — IFMG, Campus São João Evangelista.

## Licença

MIT (ver `LICENSE`).
