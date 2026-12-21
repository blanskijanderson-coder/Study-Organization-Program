"""LangGraph: geração, esclarecimento, cálculo e revisão, com checkpoints SQLite."""

import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, TypedDict
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, StateSnapshot, interrupt

from ia import PedidoEstudo, Sugestoes, gerar_atividades
from regras import PERCENTUAIS, distribuir_minutos, validar_contexto, validar_entrada, validar_percentuais

Origem = Literal["demo", "gemini"]
Gerador = Callable[[PedidoEstudo, str], Sugestoes]
PADRAO_ID = r"(?:pb|esq)-[0-9a-f]{12}"


class EstadoPlano(TypedDict, total=False):
    materia: str
    minutos: int
    modo: str
    origem: Origem
    nivel: str
    detalhes: str
    criado_em: str
    titulo: str
    atividades: str
    modelo: str
    plano: dict[str, int]
    percentuais: dict[str, int]
    percentuais_sugeridos: dict[str, int]
    justificativa: str
    suposicoes: list[str]
    avaliacao: str
    mensagem: str
    perguntas: list[str]
    respostas: list[dict[str, str]]
    permitir_suposicoes: bool
    rodadas_esclarecimento: int
    contexto_anterior: dict | None
    plano_origem: str | None
    plano_anterior: dict[str, int] | None
    proposta_anterior: dict | None
    parametros_gerados: dict
    revisoes: int
    aprovado: bool
    fase: str


def _parametros(estado: dict) -> dict:
    return {
        "materia": estado["materia"],
        "minutos": estado["minutos"],
        "modo": estado["modo"],
        "nivel": estado.get("nivel", "inicial"),
        "detalhes": estado.get("detalhes", ""),
    }


def _ajuste(estado: dict, decisao: dict) -> dict:
    dados = _parametros(estado) | {k: decisao[k] for k in _parametros(estado) if k in decisao}
    dados["materia"] = validar_entrada(dados["materia"], dados["minutos"], dados["modo"])
    dados["detalhes"] = validar_contexto(dados["nivel"], dados["detalhes"])
    return dados


def construir_grafo(checkpointer: SqliteSaver, gerador: Gerador | None = None):
    gerar = gerador or gerar_atividades

    def gerar_sugestoes(estado: EstadoPlano) -> dict:
        pedido = PedidoEstudo(
            **_parametros(estado),
            respostas=estado.get("respostas", []),
            contexto_anterior=estado.get("contexto_anterior"),
            permitir_suposicoes=estado.get("permitir_suposicoes", False),
            roteiro_anterior=estado.get("atividades", ""),
        )
        sugestoes = gerar(pedido, estado["origem"])
        resposta = sugestoes.resposta
        resultado = {
            "avaliacao": resposta.status,
            "mensagem": resposta.mensagem,
            "perguntas": resposta.perguntas,
            "modelo": sugestoes.modelo,
            "titulo": resposta.titulo or estado["materia"][:60],
            "fase": "esclarecimento" if resposta.status != "valido" else "gerando",
        }
        if resposta.status == "valido":
            resultado |= {
                "atividades": sugestoes.texto,
                "percentuais_sugeridos": validar_percentuais(
                    resposta.percentuais.model_dump(), estado["modo"]
                ),
                "justificativa": resposta.justificativa,
                "suposicoes": resposta.suposicoes,
            }
        return resultado

    def esclarecer_assunto(estado: EstadoPlano) -> dict:
        decisao = interrupt(
            {
                "tipo": "esclarecimento",
                "avaliacao": estado["avaliacao"],
                "mensagem": estado["mensagem"],
                "perguntas": estado.get("perguntas", []),
            }
        )
        dados = _ajuste(estado, decisao)
        respostas = [] if dados["materia"] != estado["materia"] else estado.get("respostas", [])
        return dados | {
            "respostas": (respostas + decisao["respostas"])[-9:],
            "permitir_suposicoes": True,
            "rodadas_esclarecimento": estado.get("rodadas_esclarecimento", 0) + 1,
            "fase": "gerando",
        }

    def calcular_plano(estado: EstadoPlano) -> dict:
        pesos = estado.get("percentuais_sugeridos", PERCENTUAIS[estado["modo"]])
        return {
            "plano_anterior": estado.get("plano"),
            "plano": distribuir_minutos(estado["minutos"], estado["modo"], pesos),
            "percentuais": dict(pesos),
            "parametros_gerados": _parametros(estado),
            "revisoes": estado.get("revisoes", 0) + (1 if estado.get("plano") else 0),
            "aprovado": False,
            "fase": "revisao",
        }

    def revisar_plano(estado: EstadoPlano) -> dict:
        # Ao retomar, o nó recomeça; nenhuma chamada à IA fica antes do interrupt.
        decisao = interrupt({"tipo": "revisao_humana", "plano": estado["plano"]})
        if not isinstance(decisao, dict):
            raise ValueError("A revisão precisa de uma decisão válida.")
        if decisao.get("acao") == "aprovar":
            return {"aprovado": True, "fase": "aprovado"}
        if decisao.get("acao") != "ajustar":
            raise ValueError("Escolha aprovar ou ajustar.")
        dados = _ajuste(estado, decisao)
        mesmo_assunto = dados["materia"] == estado["materia"]
        return dados | {
            "proposta_anterior": {
                "plano": estado["plano"],
                "atividades": estado["atividades"],
                "percentuais": estado.get("percentuais", PERCENTUAIS[estado["modo"]]),
                "parametros": estado.get("parametros_gerados", _parametros(estado)),
            },
            "respostas": estado.get("respostas", []) if mesmo_assunto else [],
            "permitir_suposicoes": mesmo_assunto,
            "aprovado": False,
            "fase": "gerando",
        }

    grafo = StateGraph(EstadoPlano)
    grafo.add_node("gerar_atividades", gerar_sugestoes)
    grafo.add_node("esclarecer_assunto", esclarecer_assunto)
    grafo.add_node("calcular_plano", calcular_plano)
    grafo.add_node("revisar_plano", revisar_plano)
    grafo.add_edge(START, "gerar_atividades")
    grafo.add_conditional_edges(
        "gerar_atividades",
        lambda estado: "pronto" if estado["avaliacao"] == "valido" else "perguntar",
        {"pronto": "calcular_plano", "perguntar": "esclarecer_assunto"},
    )
    grafo.add_edge("esclarecer_assunto", "gerar_atividades")
    grafo.add_edge("calcular_plano", "revisar_plano")
    grafo.add_conditional_edges(
        "revisar_plano",
        lambda estado: "fim" if estado["aprovado"] else "ajustar",
        {"fim": END, "ajustar": "gerar_atividades"},
    )
    return grafo.compile(checkpointer=checkpointer)


def novo_identificador() -> str:
    return f"esq-{uuid4().hex[:12]}"


def configuracao(identificador: str) -> dict:
    # IDs antigos continuam válidos; a interface não exige mais copiá-los.
    if not isinstance(identificador, str) or not re.fullmatch(PADRAO_ID, identificador):
        raise ValueError("Identificador de planejamento inválido.")
    return {"configurable": {"thread_id": identificador}, "recursion_limit": 30}


@contextmanager
def abrir_grafo(banco: str | Path, gerador: Gerador | None = None) -> Iterator:
    caminho = Path(banco)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(caminho)) as checkpointer:
        yield construir_grafo(checkpointer, gerador)


def _tem_nomes(conexao: sqlite3.Connection) -> bool:
    return (
        conexao.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'nomes_planejamentos'"
        ).fetchone()
        is not None
    )


def _nomes_personalizados(banco: str | Path) -> dict[str, str]:
    with closing(sqlite3.connect(str(banco))) as conexao:
        if not _tem_nomes(conexao):
            return {}
        return dict(conexao.execute("SELECT thread_id, titulo FROM nomes_planejamentos"))


def _com_nome_personalizado(banco: str | Path, estado: StateSnapshot) -> StateSnapshot:
    identificador = estado.config["configurable"]["thread_id"]
    titulo = _nomes_personalizados(banco).get(identificador)
    if titulo:
        return estado._replace(values=estado.values | {"titulo": titulo})
    return estado


def consultar_plano(banco: str | Path, identificador: str) -> StateSnapshot:
    with abrir_grafo(banco) as grafo:
        estado = grafo.get_state(configuracao(identificador))
    if not estado.values:
        raise ValueError("Planejamento não encontrado. Escolha outro no histórico lateral.")
    return _com_nome_personalizado(banco, estado)


def renomear_plano(banco: str | Path, identificador: str, titulo: str) -> None:
    if not isinstance(titulo, str) or not titulo.strip():
        raise ValueError("Informe um nome para o planejamento.")
    titulo = " ".join(titulo.split())
    if len(titulo) > 60:
        raise ValueError("Use até 60 caracteres para o nome do planejamento.")
    consultar_plano(banco, identificador)
    # O nome é um dado do histórico, não uma etapa da execução do grafo.
    # update_state aqui apagaria o interrupt pendente e impediria a revisão.
    with closing(sqlite3.connect(str(banco))) as conexao, conexao:
        conexao.execute(
            "CREATE TABLE IF NOT EXISTS nomes_planejamentos "
            "(thread_id TEXT PRIMARY KEY, titulo TEXT NOT NULL)"
        )
        conexao.execute(
            "INSERT INTO nomes_planejamentos (thread_id, titulo) VALUES (?, ?) "
            "ON CONFLICT(thread_id) DO UPDATE SET titulo = excluded.titulo",
            (identificador, titulo),
        )


def excluir_plano(banco: str | Path, identificador: str, *, confirmado: bool = False) -> None:
    if confirmado is not True:
        raise ValueError("Confirme a exclusão: esta ação é irreversível.")
    consultar_plano(banco, identificador)
    with closing(sqlite3.connect(str(banco))) as conexao, conexao:
        # Mesmas tabelas de SqliteSaver.delete_thread (versão fixada 3.2).
        # Uma única transação inclui o nome; qualquer falha desfaz TODA a exclusão.
        conexao.execute("DELETE FROM writes WHERE thread_id = ?", (identificador,))
        conexao.execute("DELETE FROM checkpoints WHERE thread_id = ?", (identificador,))
        if _tem_nomes(conexao):
            conexao.execute("DELETE FROM nomes_planejamentos WHERE thread_id = ?", (identificador,))


def listar_planos(banco: str | Path) -> list[dict]:
    """Lê o checkpoint mais recente por thread pela API pública, sem novo cadastro."""
    if not Path(banco).exists():
        return []
    nomes = _nomes_personalizados(banco)
    planos, vistos = [], set()
    with SqliteSaver.from_conn_string(str(banco)) as checkpointer:
        for item in checkpointer.list(None):
            config = item.config["configurable"]
            identificador = config["thread_id"]
            if (
                config.get("checkpoint_ns")
                or identificador in vistos
                or not re.fullmatch(PADRAO_ID, identificador)
            ):
                continue
            valores = item.checkpoint.get("channel_values", {})
            # O primeiro checkpoint de criação ainda pode conter apenas __start__.
            if not valores.get("materia"):
                continue
            vistos.add(identificador)
            fase = valores.get("fase") or (
                "aprovado" if valores.get("aprovado") else "revisao" if valores.get("plano") else "gerando"
            )
            planos.append(
                {
                    "id": identificador,
                    "titulo": nomes.get(identificador) or valores.get("titulo") or valores["materia"][:60],
                    "materia": valores["materia"],
                    "fase": fase,
                    "criado_em": valores.get("criado_em", ""),
                }
            )
    return planos


def iniciar_plano(
    banco: str | Path,
    identificador: str,
    materia: str,
    minutos: int,
    modo: str = "normal",
    origem: Origem = "demo",
    gerador: Gerador | None = None,
    *,
    nivel: str = "inicial",
    detalhes: str = "",
    plano_origem: str | None = None,
) -> StateSnapshot:
    materia = validar_entrada(materia, minutos, modo)
    detalhes = validar_contexto(nivel, detalhes)
    if origem not in ("demo", "gemini"):
        raise ValueError("Escolha demonstração ou Gemini.")
    config = configuracao(identificador)
    contexto = None
    if plano_origem:
        if plano_origem == identificador:
            raise ValueError("Uma continuação precisa de um novo planejamento.")
        anterior = consultar_plano(banco, plano_origem).values
        if not anterior.get("plano"):
            raise ValueError("Gere o roteiro anterior antes de usá-lo como contexto.")
        contexto = {
            k: anterior.get(k)
            for k in ("materia", "titulo", "nivel", "detalhes", "atividades", "respostas", "aprovado")
        }
    with abrir_grafo(banco, gerador) as grafo:
        existente = grafo.get_state(config)
        if existente.values:
            return _com_nome_personalizado(banco, existente)
        grafo.invoke(
            {
                "materia": materia,
                "minutos": minutos,
                "modo": modo,
                "origem": origem,
                "nivel": nivel,
                "detalhes": detalhes,
                "criado_em": datetime.now(timezone.utc).isoformat(),
                "titulo": materia[:60],
                "aprovado": False,
                "revisoes": 0,
                "respostas": [],
                "permitir_suposicoes": False,
                "rodadas_esclarecimento": 0,
                "contexto_anterior": contexto,
                "plano_origem": plano_origem,
                "fase": "gerando",
            },
            config,
        )
        return _com_nome_personalizado(banco, grafo.get_state(config))


def enviar_revisao(
    banco: str | Path,
    identificador: str,
    acao: str,
    minutos: int | None = None,
    modo: str | None = None,
    gerador: Gerador | None = None,
    *,
    materia: str | None = None,
    nivel: str | None = None,
    detalhes: str | None = None,
) -> StateSnapshot:
    config = configuracao(identificador)
    with abrir_grafo(banco, gerador) as grafo:
        atual = grafo.get_state(config)
        if not atual.values:
            raise ValueError("Planejamento não encontrado.")
        if atual.values.get("aprovado"):
            if acao == "aprovar":
                return _com_nome_personalizado(banco, atual)
            raise ValueError("Este planejamento já foi aprovado. Continue em uma nova sessão.")
        if atual.next != ("revisar_plano",) or not any(t.interrupts for t in atual.tasks):
            raise ValueError("Este planejamento ainda não está aguardando revisão.")
        decisao = {"acao": acao}
        if acao == "ajustar":
            valores = {
                "minutos": minutos,
                "modo": modo,
                "materia": materia,
                "nivel": nivel,
                "detalhes": detalhes,
            }
            dados = _ajuste(atual.values, {k: v for k, v in valores.items() if v is not None})
            if dados == _parametros(atual.values):
                return _com_nome_personalizado(banco, atual)
            decisao |= dados
        elif acao != "aprovar":
            raise ValueError("Escolha aprovar ou ajustar.")
        grafo.invoke(Command(resume=decisao), config)
        return _com_nome_personalizado(banco, grafo.get_state(config))


def responder_esclarecimento(
    banco: str | Path,
    identificador: str,
    respostas: dict[str, str],
    *,
    materia: str,
    nivel: str,
    detalhes: str,
    permitir_suposicoes: bool = False,
    gerador: Gerador | None = None,
) -> StateSnapshot:
    config = configuracao(identificador)
    with abrir_grafo(banco, gerador) as grafo:
        atual = grafo.get_state(config)
        if not atual.values or atual.next != ("esclarecer_assunto",):
            raise ValueError("Este planejamento não está aguardando esclarecimentos.")
        dados = _ajuste(atual.values, {"materia": materia, "nivel": nivel, "detalhes": detalhes})
        perguntas = atual.values.get("perguntas", [])
        if not isinstance(respostas, dict) or any(p not in perguntas for p in respostas):
            raise ValueError("Responda às perguntas deste planejamento.")
        if any(not isinstance(r, str) or len(r) > 1000 for r in respostas.values()):
            raise ValueError("Use até 1.000 caracteres por resposta.")
        novas = [{"pergunta": p, "resposta": r.strip()} for p, r in respostas.items() if r.strip()]
        mudou = dados != _parametros(atual.values)
        if not novas and not mudou and not permitir_suposicoes:
            raise ValueError("Responda a uma pergunta, detalhe o objetivo ou escolha seguir com suposições.")
        if permitir_suposicoes and atual.values["avaliacao"] == "invalido" and not mudou and not novas:
            raise ValueError("Explique primeiro o que deseja estudar nesse assunto.")
        grafo.invoke(Command(resume=dados | {"respostas": novas}), config)
        return _com_nome_personalizado(banco, grafo.get_state(config))


def tentar_geracao_novamente(
    banco: str | Path, identificador: str, gerador: Gerador | None = None
) -> StateSnapshot:
    config = configuracao(identificador)
    with abrir_grafo(banco, gerador) as grafo:
        atual = grafo.get_state(config)
        if not atual.values or atual.next != ("gerar_atividades",):
            raise ValueError("Este planejamento não possui uma geração pendente.")
        grafo.invoke(None, config)
        return _com_nome_personalizado(banco, grafo.get_state(config))
