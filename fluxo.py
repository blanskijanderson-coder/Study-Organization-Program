"""LangGraph de três nós, com revisão humana e checkpoints em SQLite.

Leia construir_grafo para entender o fluxo; as funções ao final ligam a UI
ao mesmo grafo e abrem/fecham a conexão SQLite em cada operação.
"""

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, TypedDict
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, StateSnapshot, interrupt

from ia import Sugestoes, gerar_atividades
from regras import PERCENTUAIS, distribuir_minutos, validar_entrada

Origem = Literal["demo", "gemini"]
Gerador = Callable[[str, str], Sugestoes]


class EstadoPlano(TypedDict, total=False):
    materia: str
    minutos: int
    modo: str
    origem: Origem
    criado_em: str
    atividades: str
    modelo: str
    plano: dict[str, int]
    percentuais: dict[str, int]
    plano_anterior: dict[str, int] | None
    revisoes: int
    aprovado: bool


def construir_grafo(checkpointer: SqliteSaver, gerador: Gerador | None = None):
    gerar = gerador or gerar_atividades

    def gerar_sugestoes(estado: EstadoPlano) -> dict:
        sugestoes = gerar(estado["materia"], estado["origem"])
        return {"atividades": sugestoes.texto, "modelo": sugestoes.modelo}

    def calcular_plano(estado: EstadoPlano) -> dict:
        anterior = estado.get("plano")
        return {
            "plano_anterior": anterior,
            "plano": distribuir_minutos(estado["minutos"], estado["modo"]),
            "percentuais": dict(PERCENTUAIS[estado["modo"]]),
            "revisoes": estado.get("revisoes", 0) + (1 if anterior else 0),
            "aprovado": False,
        }

    def revisar_plano(estado: EstadoPlano) -> dict:
        # Ao retomar, este nó recomeça. Geração e cálculos ficam em outros nós.
        decisao = interrupt({"tipo": "revisao_humana", "plano": estado["plano"]})
        if not isinstance(decisao, dict):
            raise ValueError("A revisão precisa de uma decisão válida.")
        if decisao.get("acao") == "aprovar":
            return {"aprovado": True}
        if decisao.get("acao") != "ajustar":
            raise ValueError("Escolha aprovar ou ajustar.")
        validar_entrada(estado["materia"], decisao.get("minutos"), decisao.get("modo"))
        return {"minutos": decisao["minutos"], "modo": decisao["modo"], "aprovado": False}

    grafo = StateGraph(EstadoPlano)
    grafo.add_node("gerar_atividades", gerar_sugestoes)
    grafo.add_node("calcular_plano", calcular_plano)
    grafo.add_node("revisar_plano", revisar_plano)
    grafo.add_edge(START, "gerar_atividades")
    grafo.add_edge("gerar_atividades", "calcular_plano")
    grafo.add_edge("calcular_plano", "revisar_plano")
    grafo.add_conditional_edges(
        "revisar_plano",
        lambda estado: "fim" if estado["aprovado"] else "ajustar",
        {"fim": END, "ajustar": "calcular_plano"},
    )
    return grafo.compile(checkpointer=checkpointer)


def novo_identificador() -> str:
    return f"pb-{uuid4().hex[:12]}"


def configuracao(identificador: str) -> dict:
    if not isinstance(identificador, str) or not re.fullmatch(r"pb-[0-9a-f]{12}", identificador):
        raise ValueError("Use um código de planejamento no formato pb-012345abcdef.")
    return {"configurable": {"thread_id": identificador}, "recursion_limit": 20}


@contextmanager
def abrir_grafo(banco: str | Path, gerador: Gerador | None = None) -> Iterator:
    caminho = Path(banco)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(caminho)) as checkpointer:
        yield construir_grafo(checkpointer, gerador)


def consultar_plano(banco: str | Path, identificador: str) -> StateSnapshot:
    config = configuracao(identificador)
    with abrir_grafo(banco) as grafo:
        estado = grafo.get_state(config)
    if not estado.values:
        raise ValueError("Planejamento não encontrado. Confira o código e tente novamente.")
    return estado


def iniciar_plano(
    banco: str | Path,
    identificador: str,
    materia: str,
    minutos: int,
    modo: str = "normal",
    origem: Origem = "demo",
    gerador: Gerador | None = None,
) -> StateSnapshot:
    materia = validar_entrada(materia, minutos, modo)
    if origem not in ("demo", "gemini"):
        raise ValueError("Escolha demonstração ou Gemini.")
    config = configuracao(identificador)
    with abrir_grafo(banco, gerador) as grafo:
        existente = grafo.get_state(config)
        if existente.values:
            # Evita recriar um plano se o mesmo evento chegar novamente da interface.
            return existente
        grafo.invoke(
            {
                "materia": materia,
                "minutos": minutos,
                "modo": modo,
                "origem": origem,
                "criado_em": datetime.now(timezone.utc).isoformat(),
                "aprovado": False,
                "revisoes": 0,
            },
            config,
        )
        return grafo.get_state(config)


def enviar_revisao(
    banco: str | Path,
    identificador: str,
    acao: str,
    minutos: int | None = None,
    modo: str | None = None,
    gerador: Gerador | None = None,
) -> StateSnapshot:
    config = configuracao(identificador)
    with abrir_grafo(banco, gerador) as grafo:
        atual = grafo.get_state(config)
        if not atual.values:
            raise ValueError("Planejamento não encontrado.")
        if atual.values.get("aprovado"):
            if acao == "aprovar":
                return atual
            raise ValueError("Este planejamento já foi aprovado. Crie uma nova sessão para editar.")
        if not any(tarefa.interrupts for tarefa in atual.tasks):
            raise ValueError("Este planejamento ainda não está aguardando revisão.")
        if acao == "ajustar":
            validar_entrada(atual.values["materia"], minutos, modo)
            if minutos == atual.values["minutos"] and modo == atual.values["modo"]:
                return atual
        elif acao != "aprovar":
            raise ValueError("Escolha aprovar ou ajustar.")
        grafo.invoke(Command(resume={"acao": acao, "minutos": minutos, "modo": modo}), config)
        return grafo.get_state(config)


def tentar_geracao_novamente(
    banco: str | Path, identificador: str, gerador: Gerador | None = None
) -> StateSnapshot:
    config = configuracao(identificador)
    with abrir_grafo(banco, gerador) as grafo:
        atual = grafo.get_state(config)
        if not atual.values or atual.next != ("gerar_atividades",):
            raise ValueError("Este planejamento não possui uma geração pendente.")
        # None repete a tarefa que falhou usando a entrada já registrada no checkpoint.
        grafo.invoke(None, config)
        return grafo.get_state(config)
