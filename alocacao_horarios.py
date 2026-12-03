"""
Alocação de horários acadêmicos - IFMG, Campus São João Evangelista
===================================================================

Matheurística GRASP + HiGHS para a grade horária dos períodos ímpares do curso
de Bacharelado em Sistemas de Informação (25 disciplinas, 15 professores,
80 aulas semanais, 4 salas e 4 laboratórios).

Métodos comparados (mesmo limite de tempo por execução, ``tempo_total``):
    M1  HiGHS isolado (modelo de Programação Linear Inteira)
    M2  GRASP isolado
    M3  GRASP + HiGHS (a melhor grade do GRASP é fornecida como MIP start)

Modelo
    Restrições obrigatórias: carga de aulas de cada disciplina; no máximo um
    bloco por disciplina por dia; sem conflitos de turma, professor e ambiente;
    blocos que não atravessam o intervalo; horário restrito de Álgebra Linear
    (ALI): somente à tarde, nos horários 1 e 2.
    Penalidades (Z = Phi_c + Phi_p + Phi_g, com pesos definidos em PESOS):
        Phi_c  blocos de tamanho fora do padrão preferido da disciplina
        Phi_p  professor com exatamente uma aula em um dia/turno
        Phi_g  turma com aulas nos horários 1, 2, 4 e 5 e o horário 3 vago

Uso (Google Colab)
    !pip install highspy
    %run alocacao_horarios.py

    O tamanho do experimento é definido por MODO ("teste" ou "completo").
    Sem o highspy instalado, apenas o GRASP (M2) é executado.

Saídas (no diretório de trabalho)
    resultados_experimentos.csv   uma linha por execução
    melhor_grade_*.csv            melhor grade de cada método
    logs_highs/                   log do HiGHS de cada execução

Convenções
    Os horários 1 e 2 antecedem o intervalo do turno; 3, 4 e 5 o sucedem.
    Os professores são identificados por códigos anônimos (P1 a P15).
"""

from __future__ import annotations

import csv
import os
import platform
import random
import statistics
import sys
import time
from collections import defaultdict

# ============================================================
# 1. CONFIGURAÇÕES
# ============================================================

# Perfil de execução: "teste" (rápido, para conferir o funcionamento) ou
# "completo" (experimentos reportados no artigo).
MODO = "completo"

PERFIS = {
    # Por perfil: número de execuções (M1, M2 e M3) e tempo máximo por execução (s).
    "teste":    {"execucoes": 3,  "tempo_total": 20},
    "completo": {"execucoes": 10, "tempo_total": 300},
}

PARAMETROS = {
    "execucoes": PERFIS[MODO]["execucoes"],
    "tempo_total": PERFIS[MODO]["tempo_total"],  # limite por execução (s), igual em M1, M2 e M3
    "iteracoes_grasp": 200,          # N: máximo de iterações da fase GRASP no híbrido (M3)
    "fracao_tempo_grasp": 0.20,      # fração de tempo_total reservada à fase GRASP no híbrido
    "alpha": 0.30,                   # parâmetro da RCL (0 = guloso, 1 = aleatório)
    "prob_composicao_otima": 0.85,   # prob. de sortear, na construção, uma composição de menor Phi_c
    "max_tentativas_construcao": 50, # reinícios permitidos quando a construção fica sem posição viável
    "seed_base": 100,                # semente do GRASP (M2: seed_base+i; M3: seed_base+1000+i)
    "mip_gap": 0.0,                  # gap relativo de otimalidade (mip_rel_gap) do HiGHS
    "threads_solver": 0,             # número de threads do HiGHS (0 = automático)
    "solver_verbose": False,         # True: também imprime o log do HiGHS no console
    "salvar_logs_solver": True,      # grava o log de cada execução em logs_highs/
}

# Pesos da função objetivo: lambda_c, lambda_p e lambda_g, respectivamente.
PESOS = {"bloco": 1, "professor_isolado": 1, "janela": 1}

DIAS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta"]
TURNOS = ["Manhã", "Tarde"]
HORARIOS = [1, 2, 3, 4, 5]

# Blocos permitidos, como (horário inicial, tamanho). Um bloco não atravessa o
# intervalo do turno, que ocorre entre os horários 2 e 3.
BLOCOS_PERMITIDOS = [(1, 1), (2, 1), (3, 1), (4, 1), (5, 1),
                     (1, 2), (3, 2), (4, 2), (3, 3)]

# Ambientes considerados. O laboratório intermediário só é permitido às
# disciplinas de extensão listadas em CODIGOS_EXTENSAO_AUTORIZADOS.
AMBIENTES = {
    "laboratorio": ["LAB03", "LAB04", "LAB05"],
    "laboratorio_intermediario": ["LAB06"],
    "sala": ["SALA01", "SALA02", "SALA03", "SALA04"],
}
CODIGOS_EXTENSAO_AUTORIZADOS = {"EEX I", "OAE"}

# ============================================================
# 2. DADOS DA INSTÂNCIA (Tabela 1 do artigo)
# ============================================================


def disciplina(periodo, codigo, nome, professor, aulas, tipo_ambiente,
               blocos_preferidos, extensao=False, so_tarde_1_2=False):
    """Cria o registro de uma disciplina.

    blocos_preferidos: tamanhos de bloco desejados (conjunto K_i* do artigo).
    extensao: disciplina de extensão (pode usar o laboratório intermediário).
    so_tarde_1_2: restringe a disciplina à tarde, nos horários 1 e 2.
    """
    return {"periodo": periodo, "codigo": codigo, "nome": nome,
            "professor": professor, "aulas": aulas,
            "tipo_ambiente": tipo_ambiente,
            "blocos_preferidos": set(blocos_preferidos),
            "extensao": extensao, "somente_tarde_primeiros_dois": so_tarde_1_2}


DISCIPLINAS = [
    # 1º período
    disciplina(1, "INP", "Introdução à Programação", "P1", 6, "laboratorio", [2, 3]),
    disciplina(1, "LOM", "Lógica Matemática", "P2", 2, "sala", [2]),
    disciplina(1, "PIN", "Inglês Instrumental", "P3", 2, "sala", [2]),
    disciplina(1, "ICO", "Introdução à Computação", "P4", 2, "sala", [2]),
    disciplina(1, "ETL", "Ética e Legislação", "P5", 2, "sala", [2]),
    # 3º período
    disciplina(3, "AED II", "Algoritmos e Estrutura de Dados II", "P1", 4, "laboratorio", [2]),
    disciplina(3, "CAL I", "Cálculo Diferencial e Integral I", "P2", 4, "sala", [2]),
    disciplina(3, "ALI", "Álgebra Linear", "P6", 3, "sala", [2, 3], so_tarde_1_2=True),
    disciplina(3, "MCI", "Metodologia Científica", "P7", 2, "laboratorio", [2]),
    disciplina(3, "ACO", "Arquitetura de Computadores", "P4", 3, "sala", [2, 3]),
    disciplina(3, "BDA I", "Banco de Dados I", "P5", 4, "laboratorio", [2]),
    disciplina(3, "GPE", "Gestão de Pessoas", "P8", 2, "sala", [2]),
    disciplina(3, "EEX I", "Eventos Extensionistas I", "P1", 6, "laboratorio", [3], extensao=True),
    # 5º período
    disciplina(5, "SOP", "Sistemas Operacionais", "P9", 2, "laboratorio", [2]),
    disciplina(5, "MAD", "Matemática Discreta", "P6", 3, "sala", [2, 3]),
    disciplina(5, "RCO II", "Redes de Computadores II", "P10", 2, "sala", [2]),
    disciplina(5, "LPR II", "Linguagem de Programação II", "P7", 4, "laboratorio", [2]),
    disciplina(5, "ESO II", "Engenharia de Software II", "P11", 3, "laboratorio", [3]),
    disciplina(5, "OAE", "Organização de Atividades Extensionistas", "P12", 5, "laboratorio", [2, 3], extensao=True),
    # 7º período
    disciplina(7, "GPJ", "Gerência de Projetos", "P11", 2, "laboratorio", [2]),
    disciplina(7, "DEW II", "Desenvolvimento Web II", "P13", 4, "laboratorio", [2]),
    disciplina(7, "IAR", "Inteligência Artificial", "P7", 4, "laboratorio", [2]),
    disciplina(7, "EMP", "Empreendedorismo e Plano de Negócios", "P14", 4, "sala", [2]),
    disciplina(7, "PTCC", "Projeto de Trabalho de Conclusão de Curso", "P10", 3, "laboratorio", [2, 3]),
    disciplina(7, "SAS", "Segurança e Auditoria de Sistemas", "P15", 2, "laboratorio", [2]),
]

NOMES_AMB = [a for lst in AMBIENTES.values() for a in lst]
AMB_ID = {a: i for i, a in enumerate(NOMES_AMB)}
PERIODOS = [1, 3, 5, 7]
PER_ID = {p: i for i, p in enumerate(PERIODOS)}
PROFESSORES = sorted({d["professor"] for d in DISCIPLINAS}, key=lambda x: int(x[1:]))
PROF_ID = {p: i for i, p in enumerate(PROFESSORES)}
DISC_ID = {d["codigo"]: i for i, d in enumerate(DISCIPLINAS)}
DISC_POR_CODIGO = {d["codigo"]: d for d in DISCIPLINAS}


def ambientes_compativeis(d):
    """Ambientes em que a disciplina pode ser ministrada (conjunto R_i do artigo)."""
    if d["tipo_ambiente"] == "sala":
        return list(AMBIENTES["sala"])
    labs = list(AMBIENTES["laboratorio"])
    if d["extensao"] and d["codigo"] in CODIGOS_EXTENSAO_AUTORIZADOS:
        labs += AMBIENTES["laboratorio_intermediario"]
    return labs


def bloco_permitido(d, turno, inicio, duracao):
    """Indica se o bloco é permitido à disciplina; só ALI tem restrição (tarde, horários 1 e 2)."""
    if d["somente_tarde_primeiros_dois"]:
        if turno != "Tarde" or inicio + duracao - 1 > 2:
            return False
    return True


def validar_instancia():
    """Confere os totais da instância (disciplinas, professores, aulas e ambientes)."""
    assert len(DISCIPLINAS) == 25
    assert sum(d["aulas"] for d in DISCIPLINAS) == 80
    assert len(PROFESSORES) == 15
    assert sum(d["aulas"] for d in DISCIPLINAS if d["tipo_ambiente"] == "laboratorio") == 51
    assert sum(d["aulas"] for d in DISCIPLINAS if d["tipo_ambiente"] == "sala") == 29
    assert len(NOMES_AMB) == len(set(NOMES_AMB))
    print("Instância validada: 25 disciplinas, 15 professores, 80 aulas.")


# ============================================================
# 3. CANDIDATOS (blocos possíveis) - estruturas pré-computadas
# ============================================================


class Cand:
    """Bloco candidato: corresponde a uma variável b[i,j,s,h,k,r] do modelo.

    Guarda os dados do bloco e chaves pré-computadas (professor, turma e ambiente
    por horário) para testar conflitos rapidamente. A posição de horário ("slot")
    é dia*10 + turno*5 + (h-1), de 0 a 49.
    """
    __slots__ = ("idx", "disc", "codigo", "dia", "turno", "inicio", "dur",
                 "amb", "k_prof", "k_per", "k_amb", "day_key", "pk", "perk",
                 "mask", "custo_bloco", "prof", "per")

    @property
    def horarios(self):
        return tuple(range(self.inicio, self.inicio + self.dur))

    @property
    def dia_nome(self):
        return DIAS[self.dia]

    @property
    def turno_nome(self):
        return TURNOS[self.turno]

    @property
    def amb_nome(self):
        return NOMES_AMB[self.amb]

    def __repr__(self):
        return (f"{self.codigo}|{DIAS[self.dia]}|{TURNOS[self.turno]}|"
                f"h{self.inicio}x{self.dur}|{self.amb_nome}")


def gerar_candidatos():
    """Gera todos os blocos candidatos válidos de todas as disciplinas."""
    cands = []
    for di, d in enumerate(DISCIPLINAS):
        prof = PROF_ID[d["professor"]]
        per = PER_ID[d["periodo"]]
        for dia in range(5):
            for turno in range(2):
                for inicio, dur in BLOCOS_PERMITIDOS:
                    if not bloco_permitido(d, TURNOS[turno], inicio, dur):
                        continue
                    for amb in ambientes_compativeis(d):
                        c = Cand()
                        c.idx = len(cands)
                        c.disc, c.codigo = di, d["codigo"]
                        c.dia, c.turno, c.inicio, c.dur = dia, turno, inicio, dur
                        c.amb = AMB_ID[amb]
                        c.prof, c.per = prof, per
                        slots = [dia * 10 + turno * 5 + (h - 1)
                                 for h in range(inicio, inicio + dur)]
                        c.k_prof = tuple(prof * 50 + s for s in slots)
                        c.k_per = tuple(per * 50 + s for s in slots)
                        c.k_amb = tuple(c.amb * 50 + s for s in slots)
                        c.day_key = di * 5 + dia
                        c.pk = (prof * 5 + dia) * 2 + turno
                        c.perk = (per * 5 + dia) * 2 + turno
                        c.mask = sum(1 << (h - 1) for h in range(inicio, inicio + dur))
                        c.custo_bloco = (0 if dur in d["blocos_preferidos"]
                                         else PESOS["bloco"])
                        cands.append(c)
    return cands


CANDS = gerar_candidatos()
# Índices dos candidatos: por disciplina, por (disciplina, tamanho) e por
# (disciplina, dia, turno, horário inicial, tamanho).
POR_DISC = defaultdict(list)
POR_DISC_DUR = defaultdict(list)
POR_POSICAO = defaultdict(list)
for _c in CANDS:
    POR_DISC[_c.disc].append(_c)
    POR_DISC_DUR[(_c.disc, _c.dur)].append(_c)
    POR_POSICAO[(_c.disc, _c.dia, _c.turno, _c.inicio, _c.dur)].append(_c)

# Máscara de ocupação (bit h-1 = horário h) do padrão de janela: horários
# 1, 2, 4 e 5 ocupados e horário 3 vago.
JANELA_MASK = 0b11011


def _janela(m):
    """1 se a máscara de ocupação é o padrão de janela; 0 caso contrário."""
    return 1 if m == JANELA_MASK else 0


# ============================================================
# 4. VALIDAÇÃO E AVALIAÇÃO INDEPENDENTES (do zero)
# ============================================================


def validar_solucao(solucao):
    """Verifica, do zero, todas as restrições obrigatórias.

    Retorna (True, mensagem) se a grade é viável e (False, motivo) caso contrário.
    É independente das estruturas incrementais do GRASP e do modelo do solver.
    """
    ocup_prof, ocup_per, ocup_amb = set(), set(), set()
    dia_disc = set()
    carga = defaultdict(int)
    for b in solucao:
        d = DISC_POR_CODIGO[b.codigo]
        h0, k = b.inicio, b.dur
        if (h0, k) not in BLOCOS_PERMITIDOS:
            return False, f"Bloco inválido (atravessa intervalo?): {b}"
        if not bloco_permitido(d, b.turno_nome, h0, k):
            return False, f"Restrição de ALI violada: {b}"
        if b.amb_nome not in ambientes_compativeis(d):
            return False, f"Ambiente incompatível: {b}"
        if (b.codigo, b.dia) in dia_disc:
            return False, f"Mais de um bloco no mesmo dia: {b}"
        dia_disc.add((b.codigo, b.dia))
        carga[b.codigo] += k
        for h in b.horarios:
            kp = (d["professor"], b.dia, b.turno, h)
            kt = (d["periodo"], b.dia, b.turno, h)
            ka = (b.amb_nome, b.dia, b.turno, h)
            if kp in ocup_prof:
                return False, f"Conflito de professor: {kp}"
            if kt in ocup_per:
                return False, f"Conflito de turma: {kt}"
            if ka in ocup_amb:
                return False, f"Conflito de ambiente: {ka}"
            ocup_prof.add(kp); ocup_per.add(kt); ocup_amb.add(ka)
    for d in DISCIPLINAS:
        if carga[d["codigo"]] != d["aulas"]:
            return False, f"{d['codigo']}: {carga[d['codigo']]} aulas (esperado {d['aulas']})"
    return True, "Solução válida."


def avaliar_solucao(solucao):
    """Calcula, do zero, Phi_c, Phi_p, Phi_g e o valor ponderado de Z."""
    phi_c = sum(1 for b in solucao
                if b.dur not in DISC_POR_CODIGO[b.codigo]["blocos_preferidos"])
    aulas_prof = defaultdict(int)
    mask = defaultdict(int)
    for b in solucao:
        d = DISC_POR_CODIGO[b.codigo]
        aulas_prof[(d["professor"], b.dia, b.turno)] += b.dur
        mask[(d["periodo"], b.dia, b.turno)] |= b.mask
    phi_p = sum(1 for n in aulas_prof.values() if n == 1)
    phi_g = sum(1 for m in mask.values() if m == JANELA_MASK)
    total = (PESOS["bloco"] * phi_c
             + PESOS["professor_isolado"] * phi_p
             + PESOS["janela"] * phi_g)
    return {"total": total, "blocos": phi_c,
            "professores": phi_p, "janelas": phi_g}


# ============================================================
# 5. ESTADO INCREMENTAL (viabilidade O(1) e custo por delta)
# ============================================================


class Estado:
    """Estado incremental de uma grade (parcial ou completa).

    Mantém conjuntos de ocupação para testar a viabilidade de um bloco em O(1) e
    atualiza o valor de Z por diferença (delta) a cada inserção ou remoção.
    """
    def __init__(self):
        self.prof, self.per, self.amb, self.dia = set(), set(), set(), set()
        self.nprof = defaultdict(int)
        self.mask = defaultdict(int)
        self.custo = 0
        self.blocos = []

    def viavel(self, c):
        """Indica se o bloco c pode ser inserido sem violar restrições obrigatórias."""
        return (c.day_key not in self.dia and self.prof.isdisjoint(c.k_prof)
                and self.per.isdisjoint(c.k_per) and self.amb.isdisjoint(c.k_amb))

    def delta(self, c):
        """Variação de Z ao inserir o bloco c no estado atual."""
        n0 = self.nprof.get(c.pk, 0)
        n1 = n0 + c.dur
        m0 = self.mask.get(c.perk, 0)
        m1 = m0 | c.mask
        return (c.custo_bloco
                + PESOS["professor_isolado"] * ((n1 == 1) - (n0 == 1))
                + PESOS["janela"] * (_janela(m1) - _janela(m0)))

    def add(self, c):
        """Insere o bloco c e atualiza ocupações e Z."""
        self.custo += self.delta(c)
        self.prof.update(c.k_prof); self.per.update(c.k_per); self.amb.update(c.k_amb)
        self.dia.add(c.day_key)
        self.nprof[c.pk] += c.dur
        self.mask[c.perk] |= c.mask
        self.blocos.append(c)

    def remove(self, c):
        """Remove o bloco c e atualiza ocupações e Z."""
        self.prof.difference_update(c.k_prof); self.per.difference_update(c.k_per)
        self.amb.difference_update(c.k_amb)
        self.dia.discard(c.day_key)
        self.nprof[c.pk] -= c.dur
        self.mask[c.perk] &= ~c.mask
        self.blocos.remove(c)
        self.custo -= self.delta(c)


# ============================================================
# 6. GRASP
# ============================================================

_COMPOSICOES = {}


def composicoes_disciplina(di):
    """Composições possíveis das a_i aulas de uma disciplina em blocos.

    Retorna (otimas, alternativas): as de menor penalidade Phi_c e as demais.
    Usa apenas tamanhos de bloco disponíveis à disciplina e no máximo 5 blocos
    (um por dia).
    """
    if di in _COMPOSICOES:
        return _COMPOSICOES[di]
    d = DISCIPLINAS[di]
    tamanhos = sorted({c.dur for c in POR_DISC[di]}, reverse=True)
    res = []

    def rec(falta, max_t, atual):
        if falta == 0:
            res.append(tuple(atual))
            return
        if len(atual) >= 5:
            return
        for t in tamanhos:
            if t <= falta and t <= max_t:
                rec(falta - t, t, atual + [t])

    rec(d["aulas"], 3, [])
    pen = lambda comp: sum(1 for t in comp if t not in d["blocos_preferidos"])
    melhor = min(pen(c) for c in res)
    otimas = [c for c in res if pen(c) == melhor]
    alternativas = [c for c in res if pen(c) > melhor]
    _COMPOSICOES[di] = (otimas, alternativas)
    return _COMPOSICOES[di]


def limite_inferior_trivial():
    """Limitante inferior trivial de Z: soma dos custos mínimos de Phi_c.

    Vale porque Phi_p e Phi_g são não negativos. Uma grade com Z igual a este
    valor é ótima.
    """
    return PESOS["bloco"] * sum(
        sum(1 for t in composicoes_disciplina(di)[0][0]
            if t not in DISCIPLINAS[di]["blocos_preferidos"])
        for di in range(len(DISCIPLINAS)))


def construir(rng, alpha, forcar_flexivel=False):
    """Fase construtiva randomizada do GRASP.

    Aloca as disciplinas em ordem crescente de flexibilidade (com perturbação
    aleatória). Cada bloco é posicionado por sorteio na lista restrita de
    candidatos (RCL) definida por alpha. Retorna None se algum bloco ficar sem
    posição viável.

    forcar_flexivel: usa sempre composições alternativas de blocos, quando existirem.
    """
    est = Estado()
    ordem = sorted(range(len(DISCIPLINAS)),
                   key=lambda di: (len(POR_DISC[di]) / max(1, DISCIPLINAS[di]["aulas"]))
                   * (0.8 + 0.4 * rng.random()))
    for di in ordem:
        otimas, alternativas = composicoes_disciplina(di)
        if alternativas and (forcar_flexivel or rng.random() > PARAMETROS["prob_composicao_otima"]):
            comp = rng.choice(alternativas)
        else:
            comp = rng.choice(otimas)
        for tam in comp:
            viaveis = [c for c in POR_DISC_DUR[(di, tam)] if est.viavel(c)]
            if not viaveis:
                return None
            aval = [(est.delta(c), c) for c in viaveis]
            dmin = min(a[0] for a in aval)
            dmax = max(a[0] for a in aval)
            lim = dmin + alpha * (dmax - dmin)
            rcl = [c for dl, c in aval if dl <= lim + 1e-9]
            est.add(rng.choice(rcl))
    return est


def busca_local(est, rng, prazo):
    """Busca local de primeira melhora, até o ótimo local ou até o instante `prazo`.

    Vizinhanças:
      N1  mover um bloco para outra posição (dia, turno, horário e ambiente)
      N2  trocar as posições de dois blocos de mesmo tamanho
      N3  trocar apenas o ambiente de um bloco
    Como o ambiente não altera Z, N3 não produz melhora estrita isoladamente; a
    mudança de ambiente útil já é coberta por N1.
    """

    def n1():
        """N1: move cada bloco para a primeira posição viável que reduz Z."""
        melhorou = False
        for c in rng.sample(est.blocos, len(est.blocos)):
            if time.time() > prazo:
                return melhorou
            custo_ini = est.custo
            est.remove(c)
            base = est.custo
            alts = POR_DISC_DUR[(c.disc, c.dur)]
            off = rng.randrange(len(alts))
            escolhido = None
            for k in range(len(alts)):
                a = alts[(off + k) % len(alts)]
                if a is not c and est.viavel(a) and base + est.delta(a) < custo_ini:
                    escolhido = a
                    break
            est.add(escolhido if escolhido else c)
            melhorou = melhorou or escolhido is not None
        return melhorou

    def n2():
        """N2: troca as posições de pares de blocos de mesmo tamanho quando Z diminui."""
        melhorou = False
        bl = list(est.blocos)
        rng.shuffle(bl)
        for i in range(len(bl)):
            for j in range(i + 1, len(bl)):
                if time.time() > prazo:
                    return melhorou
                c1, c2 = bl[i], bl[j]
                if (c1 not in est.blocos or c2 not in est.blocos
                        or c1.dur != c2.dur or c1.disc == c2.disc):
                    continue
                if (c1.dia, c1.turno, c1.inicio) == (c2.dia, c2.turno, c2.inicio):
                    continue
                custo_ini = est.custo
                est.remove(c1); est.remove(c2)
                ok = False
                for a in POR_POSICAO.get((c1.disc, c2.dia, c2.turno, c2.inicio, c1.dur), []):
                    if not est.viavel(a):
                        continue
                    est.add(a)
                    for b in POR_POSICAO.get((c2.disc, c1.dia, c1.turno, c1.inicio, c2.dur), []):
                        if est.viavel(b):
                            est.add(b)
                            if est.custo < custo_ini:
                                ok = True
                                break
                            est.remove(b)
                    if ok:
                        break
                    est.remove(a)
                if ok:
                    melhorou = True
                    bl[i] = est.blocos[-2]; bl[j] = est.blocos[-1]
                else:
                    est.add(c1); est.add(c2)
        return melhorou

    def n3():
        """N3: troca o ambiente de um bloco quando Z diminui."""
        melhorou = False
        for c in rng.sample(est.blocos, len(est.blocos)):
            if time.time() > prazo:
                return melhorou
            custo_ini = est.custo
            est.remove(c)
            base = est.custo
            alts = POR_POSICAO[(c.disc, c.dia, c.turno, c.inicio, c.dur)]
            escolhido = None
            for a in alts:
                if a is not c and est.viavel(a) and base + est.delta(a) < custo_ini:
                    escolhido = a
                    break
            est.add(escolhido if escolhido else c)
            melhorou = melhorou or escolhido is not None
        return melhorou

    while time.time() < prazo:
        if n1():
            continue
        if n2():
            continue
        if n3():
            continue
        break
    return est


def executar_grasp(seed, iteracoes=None, tempo_limite=None):
    """Executa o GRASP até `iteracoes`, `tempo_limite` ou o limitante inferior.

    Retorna a melhor grade, sua avaliação, o número de iterações, as falhas de
    construção, o tempo total e o tempo até a melhor grade (`tempo_melhor`).
    """
    rng = random.Random(seed)
    inicio = time.time()
    prazo = inicio + tempo_limite if tempo_limite else float("inf")
    iteracoes = iteracoes if iteracoes else 10 ** 12
    melhor, melhor_custo, tempo_melhor, falhas, it = None, None, None, 0, 0
    lb = limite_inferior_trivial()
    max_tent = PARAMETROS["max_tentativas_construcao"]

    while it < iteracoes and time.time() < prazo:
        if melhor is not None and melhor_custo <= lb:
            break
        it += 1
        est = None
        for t in range(max_tent):
            est = construir(rng, PARAMETROS["alpha"], forcar_flexivel=(t >= max_tent // 2))
            if est is not None:
                break
        if est is None:
            falhas += 1
            continue
        est = busca_local(est, rng, prazo)
        if melhor is None or est.custo < melhor_custo:
            melhor, melhor_custo = list(est.blocos), est.custo
            tempo_melhor = time.time() - inicio

    return {"solucao": melhor,
            "avaliacao": avaliar_solucao(melhor) if melhor else None,
            "iteracoes": it, "falhas_construcao": falhas,
            "tempo": time.time() - inicio,
            "tempo_melhor": tempo_melhor}


# ============================================================
# 7. MODELO DE PLI (HiGHS)
# ============================================================


def importar_highs():
    """Importa o highspy, com mensagem de instalação caso não esteja disponível."""
    try:
        import highspy
        return highspy
    except Exception as exc:
        raise RuntimeError("highspy indisponível. Rode: !pip install highspy") from exc


class ModeloHiGHS:
    """Modelo de PLI (Seção 3 do artigo) construído uma única vez no HiGHS.

    Permite re-otimizar várias vezes, com ou sem solução inicial (MIP start).
    """

    def __init__(self):
        highspy = importar_highs()
        self.highspy = highspy
        self.callback_ok = None  # None = ainda não testado; True/False depois
        h = highspy.Highs()
        # Log: vai para arquivo (e para o console só se solver_verbose=True)
        h.setOptionValue("output_flag", True)
        h.setOptionValue("log_to_console", bool(PARAMETROS["solver_verbose"]))
        h.setOptionValue("mip_rel_gap", float(PARAMETROS["mip_gap"]))
        if PARAMETROS["threads_solver"]:
            h.setOptionValue("threads", int(PARAMETROS["threads_solver"]))

        # Variáveis b: uma binária por bloco candidato (coluna = c.idx)
        n_b = len(CANDS)
        h.addBinaries(n_b)
        for c in CANDS:
            if c.custo_bloco > 0:
                h.changeColCost(c.idx, float(PESOS["bloco"]))

        # Carga: cada disciplina recebe exatamente a_i aulas
        for di, d in enumerate(DISCIPLINAS):
            cands_d = POR_DISC[di]
            idxs = [c.idx for c in cands_d]
            vals = [float(c.dur) for c in cands_d]
            h.addRow(float(d["aulas"]), float(d["aulas"]), len(idxs), idxs, vals)

        # No máximo um bloco por disciplina em cada dia
        por_dia = defaultdict(list)
        for c in CANDS:
            por_dia[c.day_key].append(c.idx)
        for idxs in por_dia.values():
            h.addRow(-highspy.kHighsInf, 1.0, len(idxs), idxs, [1.0] * len(idxs))

        # Conflitos: no máximo uma aula por horário para cada turma, professor e ambiente
        g_prof, g_per, g_amb = defaultdict(list), defaultdict(list), defaultdict(list)
        for c in CANDS:
            for k in c.k_prof:
                g_prof[k].append(c.idx)
            for k in c.k_per:
                g_per[k].append(c.idx)
            for k in c.k_amb:
                g_amb[k].append(c.idx)
        for grupo in (g_prof, g_per, g_amb):
            for idxs in grupo.values():
                if len(idxs) > 1:
                    h.addRow(-highspy.kHighsInf, 1.0, len(idxs), idxs, [1.0] * len(idxs))

        # Phi_p: u = tem ao menos 1 aula; v = tem ao menos 2; penalidade u - v
        por_pk = defaultdict(list)
        for c in CANDS:
            por_pk[c.pk].append(c.idx)

        u_idx, v_idx = {}, {}
        next_col = n_b
        pks_ordenados = sorted(por_pk.keys())
        h.addBinaries(2 * len(pks_ordenados))

        for pk in pks_ordenados:
            idxs = por_pk[pk]
            durs = [float(CANDS[i].dur) for i in idxs]
            ui = next_col
            vi = next_col + 1
            next_col += 2
            u_idx[pk], v_idx[pk] = ui, vi

            h.changeColCost(ui, float(PESOS["professor_isolado"]))
            h.changeColCost(vi, float(-PESOS["professor_isolado"]))

            h.addRow(0.0, highspy.kHighsInf, len(idxs) + 1, idxs + [ui], durs + [-1.0])   # n - u >= 0
            h.addRow(-highspy.kHighsInf, 0.0, len(idxs) + 1, idxs + [ui], durs + [-5.0])  # n - 5u <= 0
            h.addRow(0.0, highspy.kHighsInf, len(idxs) + 1, idxs + [vi], durs + [-2.0])   # n - 2v >= 0
            h.addRow(-highspy.kHighsInf, 1.0, len(idxs) + 1, idxs + [vi], durs + [-4.0])  # n - 4v <= 1

        # Phi_g: g >= y1 + y2 + y4 + y5 - y3 - 3 (janela: horários 1, 2, 4 e 5 ocupados e 3 vago)
        y = defaultdict(list)
        for c in CANDS:
            for hr in c.horarios:
                y[(c.perk, hr)].append(c.idx)

        perks_ordenados = sorted({c.perk for c in CANDS})
        g_idx = {}
        h.addBinaries(len(perks_ordenados))

        for pk in perks_ordenados:
            gi = next_col
            next_col += 1
            g_idx[pk] = gi
            h.changeColCost(gi, float(PESOS["janela"]))

            # g - y1 - y2 - y4 - y5 + y3 >= -3
            coef = defaultdict(float)
            coef[gi] = 1.0
            for hr in (1, 2, 4, 5):
                for idx_b in y.get((pk, hr), []):
                    coef[idx_b] -= 1.0
            for idx_b in y.get((pk, 3), []):
                coef[idx_b] += 1.0

            cols = list(coef.keys())
            vals = [coef[col] for col in cols]
            h.addRow(-3.0, highspy.kHighsInf, len(cols), cols, vals)

        self.h = h
        self.n_cols = next_col
        self.u_idx = u_idx
        self.v_idx = v_idx
        self.g_idx = g_idx

    # ---- Callback de soluções incumbentes melhoradas (usado para medir t_melhor) ----
    def _assinar_callback(self, fn_obj):
        """Registra um callback que chama fn_obj(valor_objetivo) a cada incumbente melhorada.

        Retorna uma função que cancela a assinatura, ou None se nenhuma interface
        do highspy estiver disponível.
        """
        h, hp = self.h, self.highspy
        # Interface de assinatura de eventos (versões recentes do highspy)
        try:
            canal = h.cbMipImprovingSolution

            def ev(e):
                fn_obj(e.data_out.objective_function_value)

            canal.subscribe(ev)
            return lambda: canal.unsubscribe(ev)
        except Exception:
            pass
        # Interface por setCallback/startCallback (versões anteriores)
        try:
            tipo = hp.cb.HighsCallbackType.kCallbackMipImprovingSolution

            def cb(cb_type, message, data_out, data_in, user_data):
                fn_obj(data_out.objective_function_value)

            h.setCallback(cb, None)
            h.startCallback(tipo)
            return lambda: h.stopCallback(tipo)
        except Exception:
            return None

    def resolver(self, mip_start=None, tempo_limite=60, seed=0, log=None):
        """Resolve o modelo.

        mip_start: lista de blocos (solução inicial) ou None.
        tempo_limite: tempo máximo do solver, em segundos.
        seed: semente aleatória do HiGHS.
        log: caminho do arquivo de log (opcional).

        Retorna um dicionário com a grade, sua avaliação, status, tempos, gap,
        limitante inferior e se o MIP start foi aceito. `tempo_melhor` é None quando
        o callback de incumbentes não está disponível.
        """
        h = self.h
        highspy = self.highspy
        h.clearSolver()
        h.setOptionValue("time_limit", float(max(1.0, tempo_limite)))
        h.setOptionValue("random_seed", int(seed))
        h.setOptionValue("log_file", log if (log and PARAMETROS["salvar_logs_solver"]) else "")

        start_aceito = None
        if mip_start:
            sol_vec = [0.0] * self.n_cols
            for c in mip_start:
                sol_vec[c.idx] = 1.0
            n_pk, m_pk = defaultdict(int), defaultdict(int)
            for c in mip_start:
                n_pk[c.pk] += c.dur
                m_pk[c.perk] |= c.mask
            for pk, ui in self.u_idx.items():
                sol_vec[ui] = 1.0 if n_pk[pk] >= 1 else 0.0
                sol_vec[self.v_idx[pk]] = 1.0 if n_pk[pk] >= 2 else 0.0
            for pk, gi in self.g_idx.items():
                sol_vec[gi] = 1.0 if m_pk[pk] == JANELA_MASK else 0.0
            st = h.setSolution(self.n_cols, list(range(self.n_cols)), sol_vec)
            start_aceito = (st == highspy.HighsStatus.kOk)
            if not start_aceito:
                print(f"  AVISO: setSolution retornou {st} (MIP start pode não ter sido aplicado).")

        estado_cb = {"melhor_obj": float("inf"), "tempo_melhor": None, "chamadas": 0}
        t0 = time.time()

        def ao_melhorar(obj):
            estado_cb["chamadas"] += 1
            if obj < estado_cb["melhor_obj"] - 1e-6:
                estado_cb["melhor_obj"] = obj
                estado_cb["tempo_melhor"] = time.time() - t0

        cancelar = self._assinar_callback(ao_melhorar)
        if self.callback_ok is None:
            self.callback_ok = cancelar is not None
            if not self.callback_ok:
                print("  AVISO: callback de incumbente indisponível nesta versão do highspy; "
                      "t_melhor do HiGHS será 'n/d' (use apenas t_total).")

        h.run()
        tempo = time.time() - t0

        if cancelar is not None:
            try:
                cancelar()
            except Exception:
                pass

        info = h.getInfo()
        status = h.getModelStatus()
        try:
            status_txt = h.modelStatusToString(status)
        except Exception:
            status_txt = str(status)
        otimo = ("ptimal" in status_txt)

        # primal_solution_status: 0 = nenhuma, 1 = infactível, 2 = factível
        if info.primal_solution_status != 2:
            return {"solucao": None, "avaliacao": None, "status": status_txt,
                    "otimo": False, "tempo": tempo, "tempo_melhor": None,
                    "gap": None, "limite_inferior": None,
                    "start_aceito": start_aceito, "chamadas_cb": estado_cb["chamadas"]}

        col_values = h.getSolution().col_value
        solucao = [c for c in CANDS if col_values[c.idx] > 0.5]
        ok, msg = validar_solucao(solucao)
        if not ok:
            raise RuntimeError("Solução do HiGHS falhou na validação: " + msg)
        aval = avaliar_solucao(solucao)
        gap_pct = 100.0 * float(info.mip_gap) if info.mip_gap < 1e20 else None
        lb = float(info.mip_dual_bound) if abs(info.mip_dual_bound) < 1e20 else None

        return {"solucao": solucao, "avaliacao": aval, "status": status_txt,
                "otimo": otimo, "tempo": tempo,
                "tempo_melhor": estado_cb["tempo_melhor"],  # None = não medido
                "gap": gap_pct, "limite_inferior": lb,
                "start_aceito": start_aceito, "chamadas_cb": estado_cb["chamadas"]}


# ============================================================
# 8. RELATÓRIOS
# ============================================================


def imprimir_grade(solucao):
    """Imprime a grade no console, uma tabela (horário x dia) por período e turno."""
    for periodo in PERIODOS:
        print(f"\n===== {periodo}º PERÍODO =====")
        for turno in range(2):
            print(f"-- {TURNOS[turno]} --")
            print(f"{'Hor':<4}" + "".join(f"{d:<22}" for d in DIAS))
            for h in HORARIOS:
                linha = f"{h:<4}"
                for dia in range(5):
                    cel = ""
                    for b in solucao:
                        d = DISC_POR_CODIGO[b.codigo]
                        if (d["periodo"] == periodo and b.dia == dia
                                and b.turno == turno and h in b.horarios):
                            cel = f"{b.codigo} ({b.amb_nome})"
                    linha += f"{cel:<22}"
                print(linha)


def salvar_grade_csv(solucao, arquivo):
    """Grava a grade em CSV (separador ";"), ordenada por período, dia, turno e horário."""
    with open(arquivo, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Período", "Dia", "Turno", "Horário inicial", "Duração",
                    "Código", "Disciplina", "Professor", "Ambiente"])
        ordem = sorted(solucao, key=lambda b: (DISC_POR_CODIGO[b.codigo]["periodo"],
                                               b.dia, b.turno, b.inicio))
        for b in ordem:
            d = DISC_POR_CODIGO[b.codigo]
            w.writerow([d["periodo"], DIAS[b.dia], TURNOS[b.turno], b.inicio,
                        b.dur, b.codigo, d["nome"], d["professor"], b.amb_nome])


def _media_dp(valores):
    """Média e desvio-padrão amostral, ignorando valores None; (None, None) se vazio."""
    valores = [v for v in valores if v is not None]
    if not valores:
        return None, None
    return (statistics.mean(valores),
            statistics.stdev(valores) if len(valores) > 1 else 0.0)


def _fmt(m, dp, casas=2):
    """Formata "média±desvio", ou "n/d" quando não há medida."""
    return "  n/d  " if m is None else f"{m:.{casas}f}±{dp:.{casas}f}"


def resumir(nome, linhas):
    """Linha de resumo (média±desvio) de um método a partir dos registros de suas execuções."""
    ok = [l for l in linhas if l["objetivo"] is not None]
    if not ok:
        return f"{nome:<12} sem solução"
    z = _media_dp([l["objetivo"] for l in ok])
    pc = _media_dp([l["phi_c"] for l in ok])[0]
    pp = _media_dp([l["phi_p"] for l in ok])[0]
    pg = _media_dp([l["phi_g"] for l in ok])[0]
    tt = _media_dp([l["tempo"] for l in ok])
    tm = _media_dp([l["tempo_melhor"] for l in ok])
    gaps = _media_dp([l["gap"] for l in ok])[0]
    provados = sum(1 for l in ok if l.get("otimo"))
    gap_txt = "--" if gaps is None else f"{gaps:.2f}%"
    return (f"{nome:<12} Z={z[0]:.2f}  Phi_c={pc:.2f} Phi_p={pp:.2f} Phi_g={pg:.2f}  "
            f"t_total={_fmt(*tt)}s  t_melhor={_fmt(*tm)}s  gap={gap_txt}  "
            f"viáveis={len(ok)}/{len(linhas)}  ótimo provado={provados}/{len(linhas)}")


def registro(metodo, i, solucao, tempo, tempo_melhor=None, gap=None, lb=None,
             status="", otimo=None):
    """Monta o registro (uma linha do CSV) de uma execução, avaliando a grade do zero."""
    base = {"metodo": metodo, "execucao": i, "tempo": tempo,
            "tempo_melhor": tempo_melhor, "gap": gap, "lb": lb,
            "status": status, "otimo": otimo}
    if solucao is None:
        base.update({"objetivo": None, "phi_c": None, "phi_p": None, "phi_g": None})
        return base
    a = avaliar_solucao(solucao)
    base.update({"objetivo": a["total"], "phi_c": a["blocos"],
                 "phi_p": a["professores"], "phi_g": a["janelas"]})
    return base


def _t(x):
    """Formata um tempo em segundos, ou "n/d" quando não medido."""
    return "n/d" if x is None else f"{x:.3f}s"


def informacoes_ambiente():
    """Imprime as versões de Python, sistema, CPU, RAM e highspy usadas na execução."""
    print("\nAMBIENTE:")
    print("  Python :", sys.version.split()[0])
    print("  SO     :", platform.platform())
    print("  CPU    :", platform.machine(), "| núcleos:", os.cpu_count())
    try:
        import highspy
        v = getattr(highspy, "__version__", None)
        if v is None:
            try:
                v = highspy.Highs().version()
            except Exception:
                v = "?"
        print("  highspy:", v)
    except Exception:
        print("  highspy: não instalado")
    try:
        with open("/proc/meminfo") as f:
            kb = int(f.readline().split()[1])
        print(f"  RAM    : {kb / 1024 / 1024:.1f} GB")
    except Exception:
        pass


def executar_experimentos(usar_solver=True):
    """Executa M2 (GRASP), M1 (HiGHS) e M3 (GRASP + HiGHS) e grava os resultados.

    Com usar_solver=False, executa apenas o GRASP. Cada grade é validada de forma
    independente. Gera resultados_experimentos.csv, melhor_grade_*.csv e logs_highs/.
    """
    T = PARAMETROS["tempo_total"]
    N = PARAMETROS["execucoes"]
    base = PARAMETROS["seed_base"]
    todos, melhores = [], {}
    if PARAMETROS["salvar_logs_solver"]:
        os.makedirs("logs_highs", exist_ok=True)

    def guardar(metodo, linha, solucao):
        todos.append(linha)
        if solucao and (metodo not in melhores or
                        linha["objetivo"] < melhores[metodo][0]):
            melhores[metodo] = (linha["objetivo"], solucao)

    print(f"\n### M2 - GRASP ISOLADO ({N} execuções, até {T}s cada) ###")
    for i in range(N):
        r = executar_grasp(base + i, tempo_limite=T)
        ok, msg = validar_solucao(r["solucao"]) if r["solucao"] else (False, "sem solução")
        assert ok, msg
        l = registro("GRASP", i + 1, r["solucao"], r["tempo"], r["tempo_melhor"])
        print(f"  exec {i+1:02d}: Z={l['objetivo']} | iterações={r['iteracoes']} "
              f"| t_melhor={_t(r['tempo_melhor'])} | t_total={_t(r['tempo'])}")
        guardar("GRASP", l, r["solucao"])

    if usar_solver:
        modelo = ModeloHiGHS()

        print(f"\n### M1 - HiGHS ISOLADO ({N} execuções, sementes 0..{N-1}, até {T}s cada) ###")
        for i in range(N):
            r = modelo.resolver(None, tempo_limite=T, seed=i,
                                log=f"logs_highs/M1_exec{i+1:02d}.log")
            l = registro("HiGHS", i + 1, r["solucao"], r["tempo"], r["tempo_melhor"],
                         r["gap"], r["limite_inferior"], r["status"], r["otimo"])
            gap_str = f"{r['gap']:.2f}%" if r["gap"] is not None else "--"
            print(f"  exec {i+1:02d}: Z={l['objetivo']} | status={r['status']} | gap={gap_str} "
                  f"| lb={r['limite_inferior']} | t_melhor={_t(r['tempo_melhor'])} "
                  f"| t_total={_t(r['tempo'])}")
            guardar("HiGHS", l, r["solucao"])

        print(f"\n### M3 - GRASP + HiGHS ({N} execuções, {T}s totais cada) ###")
        t_grasp = PARAMETROS["fracao_tempo_grasp"] * T
        for i in range(N):
            t0 = time.time()
            g = executar_grasp(base + 1000 + i, iteracoes=PARAMETROS["iteracoes_grasp"],
                               tempo_limite=t_grasp)
            t_apos_grasp = time.time() - t0
            restante = max(1.0, T - t_apos_grasp)
            r = modelo.resolver(g["solucao"], tempo_limite=restante, seed=i,
                                log=f"logs_highs/M3_exec{i+1:02d}.log")
            total = time.time() - t0

            z_grasp = g["avaliacao"]["total"]
            z_final = r["avaliacao"]["total"]
            if z_final < z_grasp:   # o solver melhorou a solução do GRASP
                t_melhor = (None if r["tempo_melhor"] is None
                            else t_apos_grasp + r["tempo_melhor"])
            else:                   # a melhor grade veio do GRASP
                t_melhor = g["tempo_melhor"]

            l = registro("GRASP+HiGHS", i + 1, r["solucao"], total, t_melhor,
                         r["gap"], r["limite_inferior"], r["status"], r["otimo"])
            gap_str = f"{r['gap']:.2f}%" if r["gap"] is not None else "--"
            print(f"  exec {i+1:02d}: GRASP Z={z_grasp} -> final Z={z_final} "
                  f"| start_aceito={r['start_aceito']} | status={r['status']} | gap={gap_str} "
                  f"| t_melhor={_t(t_melhor)} | t_grasp={_t(t_apos_grasp)} "
                  f"| t_solver={_t(r['tempo'])} | t_total={_t(total)}")
            guardar("GRASP+HiGHS", l, r["solucao"])

    with open("resultados_experimentos.csv", "w", newline="", encoding="utf-8-sig") as f:
        campos = ["metodo", "execucao", "objetivo", "phi_c", "phi_p", "phi_g",
                  "tempo", "tempo_melhor", "gap", "lb", "status", "otimo"]
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        w.writeheader(); w.writerows(todos)

    print("\n" + "=" * 130 + "\nRESUMO (média±desvio-padrão)\n" + "=" * 130)
    for metodo in ("HiGHS", "GRASP", "GRASP+HiGHS"):
        linhas = [l for l in todos if l["metodo"] == metodo]
        if linhas:
            print(resumir(metodo, linhas))
    print("\nObs.: t_total do M3 = fase GRASP + fase HiGHS (tempo até a prova de otimalidade).")
    for metodo, (z, sol) in melhores.items():
        nome = metodo.replace("+", "_").lower()
        salvar_grade_csv(sol, f"melhor_grade_{nome}.csv")
    if melhores:
        z, sol = min(melhores.values(), key=lambda t: t[0])
        print(f"\nMelhor grade geral (Z={z}):")
        imprimir_grade(sol)
    print("\nArquivos gerados: resultados_experimentos.csv, melhor_grade_*.csv, logs_highs/")
    return todos


# ============================================================
# 9. EXECUÇÃO PRINCIPAL
# ============================================================


def main():
    """Valida a instância, informa o ambiente e executa os experimentos."""
    print("=" * 70)
    print("ALOCAÇÃO DE HORÁRIOS - IFMG SJE | GRASP + HiGHS | modo:", MODO)
    print("=" * 70)
    validar_instancia()
    print(f"Candidatos (variáveis b): {len(CANDS)}")
    informacoes_ambiente()
    try:
        importar_highs()
        usar = True
    except RuntimeError as e:
        print("AVISO:", e, "\nRodando apenas o GRASP (M2).")
        usar = False
    executar_experimentos(usar_solver=usar)


if __name__ == "__main__":
    main()
