import json
import subprocess
import sys
from pathlib import Path

import pytest

from fluxo import (
    abrir_grafo,
    configuracao,
    consultar_plano,
    enviar_revisao,
    iniciar_plano,
    listar_planos,
    novo_identificador,
    responder_esclarecimento,
    tentar_geracao_novamente,
)
from ia import ErroIA, gerar_atividades

ASSUNTO = "Ownership e empréstimos em Rust"


@pytest.fixture
def banco(tmp_path):
    return tmp_path / "dados" / "teste.sqlite"


def test_ajuste_regenera_e_aprovacao_leitura_e_reenvio_nao_regeneram(banco):
    chamadas = []

    def gerador(pedido, origem):
        chamadas.append(pedido)
        return gerar_atividades(pedido, origem)

    codigo = novo_identificador()
    inicial = iniciar_plano(
        banco, codigo, ASSUNTO, 120, gerador=gerador, nivel="basico", detalhes="Revisar borrowing"
    )
    assert inicial.next == ("revisar_plano",)
    assert any(t.interrupts for t in inicial.tasks)
    assert not inicial.values["aprovado"]
    iniciar_plano(banco, codigo, ASSUNTO, 120, gerador=gerador)
    consultar_plano(banco, codigo)
    listar_planos(banco)
    assert len(chamadas) == 1
    revisado = enviar_revisao(banco, codigo, "ajustar", 40, "emergencia", gerador=gerador)
    assert revisado.values["plano"] == {"teoria": 4, "pratica": 28, "revisao": 8}
    assert revisado.values["plano_anterior"] == inicial.values["plano"]
    assert revisado.values["revisoes"] == 1
    assert revisado.values["atividades"] != inicial.values["atividades"]
    assert chamadas[-1].nivel == "basico"
    assert chamadas[-1].detalhes == "Revisar borrowing"
    assert chamadas[-1].minutos == 40
    assert chamadas[-1].modo == "emergencia"
    assert chamadas[-1].roteiro_anterior == inicial.values["atividades"]
    assert revisado.values["proposta_anterior"]["atividades"] == inicial.values["atividades"]
    igual = enviar_revisao(banco, codigo, "ajustar", 40, "emergencia", gerador=gerador)
    assert igual.values["revisoes"] == 1
    final = enviar_revisao(banco, codigo, "aprovar", gerador=gerador)
    assert final.values["aprovado"] and final.next == ()
    assert len(chamadas) == 2
    assert enviar_revisao(banco, codigo, "aprovar").values["aprovado"]
    with pytest.raises(ValueError, match="já foi aprovado"):
        enviar_revisao(banco, codigo, "ajustar", 10, "normal")


def test_nivel_e_detalhes_podem_mudar_na_revisao(banco):
    codigo = novo_identificador()
    inicial = iniciar_plano(banco, codigo, ASSUNTO, 60)
    revisado = enviar_revisao(banco, codigo, "ajustar", nivel="avancado", detalhes="Comparar Rc e Arc")
    assert revisado.values["atividades"] != inicial.values["atividades"]
    assert revisado.values["nivel"] == "avancado"
    assert revisado.values["detalhes"] == "Comparar Rc e Arc"


def test_base_editavel_e_preservacao_da_proposta_salva(banco, monkeypatch):
    from regras import PERCENTUAIS

    codigo = novo_identificador()
    inicial = iniciar_plano(banco, codigo, "Análise de gráficos", 100)
    monkeypatch.setitem(PERCENTUAIS, "normal", {"teoria": 20, "pratica": 40, "revisao": 40})
    assert consultar_plano(banco, codigo).values["percentuais"] == inicial.values["percentuais"]
    novo = enviar_revisao(banco, codigo, "ajustar", 120, "normal")
    assert novo.values["percentuais"] == {"teoria": 20, "pratica": 40, "revisao": 40}
    assert sum(novo.values["plano"].values()) == 120


def test_assunto_amplo_pausa_para_esclarecimento_e_usa_as_respostas(banco):
    codigo = novo_identificador()
    inicial = iniciar_plano(banco, codigo, "Estatística", 60)
    assert inicial.next == ("esclarecer_assunto",)
    assert any(t.interrupts for t in inicial.tasks)
    assert "plano" not in inicial.values
    pergunta = inicial.values["perguntas"][0]
    with pytest.raises(ValueError, match="Responda"):
        responder_esclarecimento(banco, codigo, {}, materia="Estatística", nivel="inicial", detalhes="")
    pronto = responder_esclarecimento(
        banco,
        codigo,
        {pergunta: "Interpretar intervalos de confiança"},
        materia="Estatística",
        nivel="basico",
        detalhes="Já sei calcular média e variância",
    )
    assert pronto.next == ("revisar_plano",)
    assert "intervalos de confiança" in pronto.values["atividades"]
    assert pronto.values["respostas"][0]["resposta"] == "Interpretar intervalos de confiança"
    assert pronto.values["rodadas_esclarecimento"] == 1
    assert pronto.values["permitir_suposicoes"]


def test_pode_seguir_com_sup_posicoes_em_assunto_amplo(banco):
    codigo = novo_identificador()
    iniciar_plano(banco, codigo, "Rust", 60)
    pronto = responder_esclarecimento(
        banco,
        codigo,
        {},
        materia="Rust",
        nivel="inicial",
        detalhes="",
        permitir_suposicoes=True,
    )
    assert pronto.next == ("revisar_plano",)
    assert pronto.values["suposicoes"]


def test_entrada_sem_intencao_pode_ser_corrigida_sem_perder_planejamento(banco):
    codigo = novo_identificador()
    inicial = iniciar_plano(banco, codigo, "bom dia flor do dia", 60)
    assert inicial.values["avaliacao"] == "invalido"
    assert "plano" not in inicial.values
    with pytest.raises(ValueError, match="Explique"):
        responder_esclarecimento(
            banco,
            codigo,
            {},
            materia="bom dia flor do dia",
            nivel="inicial",
            detalhes="",
            permitir_suposicoes=True,
        )
    pronto = responder_esclarecimento(
        banco,
        codigo,
        {},
        materia="bom dia flor do dia",
        nivel="intermediario",
        detalhes="Analisar rima, metáfora e vocativo nessa expressão em português",
    )
    assert pronto.next == ("revisar_plano",)
    assert pronto.values["avaliacao"] == "valido"
    assert pronto.values["revisoes"] == 0


def test_retomada_e_historico_em_outro_processo(banco):
    codigo = novo_identificador()
    iniciar_plano(banco, codigo, ASSUNTO, 120)
    script = """
import json, sys
from fluxo import listar_planos, enviar_revisao
banco, codigo = sys.argv[1:]
assert listar_planos(banco)[0]['id'] == codigo
depois = enviar_revisao(banco, codigo, 'ajustar', 40, 'emergencia')
print(json.dumps(depois.values['plano']))
"""
    resultado = subprocess.run(
        [sys.executable, "-c", script, str(banco), codigo],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert json.loads(resultado.stdout) == {"teoria": 4, "pratica": 28, "revisao": 8}
    assert consultar_plano(banco, codigo).values["minutos"] == 40


def test_validacao_nao_altera_checkpoint(banco):
    codigo = novo_identificador()
    iniciar_plano(banco, codigo, ASSUNTO, 120)
    for minutos, modo in [(0, "normal"), (10, "invalido")]:
        with pytest.raises(ValueError):
            enviar_revisao(banco, codigo, "ajustar", minutos, modo)
    with pytest.raises(ValueError):
        enviar_revisao(banco, codigo, "ajustar", nivel="outro")
    assert consultar_plano(banco, codigo).values["minutos"] == 120
    with pytest.raises(ValueError):
        consultar_plano(banco, "outro-id")
    with pytest.raises(ValueError, match="não encontrado"):
        consultar_plano(banco, novo_identificador())


def test_continuacao_copia_contexto_sem_alterar_ou_presumir_conclusao_da_origem(banco):
    pai, filho = novo_identificador(), novo_identificador()
    original = iniciar_plano(
        banco, pai, "Probabilidade e estatística", 90, detalhes="Análise estatística de gráficos"
    )
    recebidos = []

    def gerador(pedido, origem):
        recebidos.append(pedido)
        return gerar_atividades(pedido, origem)

    novo = iniciar_plano(
        banco,
        filho,
        "Probabilidade empírica",
        60,
        gerador=gerador,
        detalhes="Já analisei gráficos; quero relacionar frequências observadas à probabilidade",
        plano_origem=pai,
    )
    assert novo.values["plano_origem"] == pai
    assert recebidos[0].contexto_anterior["atividades"] == original.values["atividades"]
    assert recebidos[0].contexto_anterior["aprovado"] is False
    assert consultar_plano(banco, pai).values == original.values
    assert novo.values["contexto_anterior"].get("contexto_anterior") is None


def test_falhas_na_criacao_e_revisao_preservam_entrada_e_ultima_proposta(banco):
    codigo = novo_identificador()

    def falhar(pedido, origem):
        raise ErroIA("Serviço indisponível")

    with pytest.raises(ErroIA):
        iniciar_plano(banco, codigo, ASSUNTO, 120, gerador=falhar)
    salvo = consultar_plano(banco, codigo)
    assert salvo.next == ("gerar_atividades",)
    assert listar_planos(banco)[0]["fase"] == "gerando"
    pronto = tentar_geracao_novamente(banco, codigo)
    with pytest.raises(ErroIA):
        enviar_revisao(banco, codigo, "ajustar", 40, "emergencia", gerador=falhar)
    pendente = consultar_plano(banco, codigo)
    assert pendente.next == ("gerar_atividades",)
    assert pendente.values["minutos"] == 40
    assert pendente.values["proposta_anterior"]["plano"] == pronto.values["plano"]
    with pytest.raises(ValueError, match="aguardando revisão"):
        enviar_revisao(banco, codigo, "aprovar")
    recuperado = tentar_geracao_novamente(banco, codigo)
    assert recuperado.values["revisoes"] == 1
    assert recuperado.values["plano_anterior"] == pronto.values["plano"]
    assert recuperado.next == ("revisar_plano",)
    with pytest.raises(ValueError, match="geração pendente"):
        tentar_geracao_novamente(banco, codigo)


def test_historico_deduplica_e_atualiza_titulo_e_status(banco):
    assert listar_planos(banco) == []
    codigos = [novo_identificador() for _ in range(3)]
    iniciar_plano(banco, codigos[0], ASSUNTO, 120)
    iniciar_plano(banco, codigos[1], "Matemática", 60)
    iniciar_plano(banco, codigos[2], "que fome", 20)
    enviar_revisao(banco, codigos[0], "ajustar", materia="Prática de piano")
    enviar_revisao(banco, codigos[0], "aprovar")
    lista = listar_planos(banco)
    assert len(lista) == 3
    assert lista[0]["id"] == codigos[0]
    assert lista[0]["titulo"] == "Prática de piano"
    assert lista[0]["fase"] == "aprovado"
    assert {p["fase"] for p in lista} == {"aprovado", "esclarecimento"}


def test_compatibilidade_com_checkpoint_antigo_sem_novos_campos(banco):
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    from fluxo import EstadoPlano

    codigo = "pb-012345abcdef"
    banco.parent.mkdir(parents=True)
    # Reproduz um checkpoint da versão anterior, parado no mesmo nó de revisão.
    antigo = StateGraph(EstadoPlano)
    antigo.add_node("gerar_atividades", lambda e: {"atividades": "Roteiro antigo", "modelo": "legado"})
    antigo.add_node(
        "calcular_plano",
        lambda e: {
            "plano": {"teoria": 36, "pratica": 60, "revisao": 24},
            "percentuais": {"teoria": 30, "pratica": 50, "revisao": 20},
        },
    )

    def revisar(estado):
        interrupt({"tipo": "revisao_humana", "plano": estado["plano"]})
        return {"aprovado": True}

    antigo.add_node("revisar_plano", revisar)
    antigo.add_edge(START, "gerar_atividades")
    antigo.add_edge("gerar_atividades", "calcular_plano")
    antigo.add_edge("calcular_plano", "revisar_plano")
    antigo.add_edge("revisar_plano", END)
    with SqliteSaver.from_conn_string(str(banco)) as saver:
        antigo.compile(checkpointer=saver).invoke(
            {
                "materia": ASSUNTO,
                "minutos": 120,
                "modo": "normal",
                "origem": "demo",
                "aprovado": False,
                "revisoes": 0,
            },
            configuracao(codigo),
        )
    assert listar_planos(banco)[0]["titulo"] == ASSUNTO
    salvo = consultar_plano(banco, codigo)
    assert salvo.values["atividades"] == "Roteiro antigo"
    novo = enviar_revisao(banco, codigo, "ajustar", 40, "emergencia")
    assert novo.next == ("revisar_plano",)
    assert novo.values["nivel"] == "inicial"
    assert novo.values["atividades"] != "Roteiro antigo"
    assert novo.values["proposta_anterior"]["atividades"] == "Roteiro antigo"
    assert enviar_revisao(banco, codigo, "aprovar").values["aprovado"]


def test_planos_isolados_e_estado_final_salvo(banco):
    primeiro, segundo = novo_identificador(), novo_identificador()
    iniciar_plano(banco, primeiro, ASSUNTO, 120)
    iniciar_plano(banco, segundo, "Coleções em Java", 60)
    enviar_revisao(banco, primeiro, "ajustar", 40, "emergencia")
    assert consultar_plano(banco, segundo).values["minutos"] == 60
    with abrir_grafo(banco) as grafo:
        assert grafo.get_state(configuracao(primeiro)).values["fase"] == "revisao"


@pytest.mark.parametrize("fase", ["revisao", "aprovado", "esclarecimento", "gerando"])
def test_renomear_preserva_checkpoint_e_nao_dispara_ia(banco, fase):
    from fluxo import renomear_plano

    codigo = novo_identificador()
    if fase == "gerando":

        def falhar(*args):
            raise ErroIA("Falha simulada")

        with pytest.raises(ErroIA):
            iniciar_plano(banco, codigo, ASSUNTO, 60, gerador=falhar)
    else:
        iniciar_plano(banco, codigo, "Estatística" if fase == "esclarecimento" else ASSUNTO, 60)
        if fase == "aprovado":
            enviar_revisao(banco, codigo, "aprovar")
    antes = consultar_plano(banco, codigo)
    renomear_plano(banco, codigo, "  Meu estudo   de hoje  ")
    depois = consultar_plano(banco, codigo)
    assert depois.values == antes.values | {"titulo": "Meu estudo de hoje"}
    assert depois.config == antes.config
    assert depois.next == antes.next and depois.tasks == antes.tasks
    assert listar_planos(banco)[0]["titulo"] == "Meu estudo de hoje"
    if fase == "revisao":
        revisado = enviar_revisao(banco, codigo, "ajustar", 20, "emergencia")
        assert revisado.values["titulo"] == "Meu estudo de hoje"
        assert enviar_revisao(banco, codigo, "aprovar").values["aprovado"]
    elif fase == "gerando":
        assert tentar_geracao_novamente(banco, codigo).values["titulo"] == "Meu estudo de hoje"
    elif fase == "esclarecimento":
        pronto = responder_esclarecimento(
            banco, codigo, {}, materia="Estatística", nivel="basico", detalhes="Estudar média e variância"
        )
        assert pronto.values["titulo"] == "Meu estudo de hoje"
        assert pronto.next == ("revisar_plano",)


@pytest.mark.parametrize("titulo", [None, "", "  ", "a" * 61])
def test_nome_invalido_preserva_planejamento(banco, titulo):
    from fluxo import renomear_plano

    codigo = novo_identificador()
    antes = iniciar_plano(banco, codigo, ASSUNTO, 60)
    with pytest.raises(ValueError):
        renomear_plano(banco, codigo, titulo)
    assert consultar_plano(banco, codigo).values == antes.values


def test_exclusao_exige_confirmacao_e_remove_todos_os_registros_do_alvo(banco):
    import sqlite3

    from fluxo import excluir_plano, renomear_plano

    alvo, outro = novo_identificador(), novo_identificador()
    iniciar_plano(banco, alvo, ASSUNTO, 60)
    iniciar_plano(banco, outro, "Prática de piano", 60)
    renomear_plano(banco, alvo, "Sessão a excluir")
    antes = consultar_plano(banco, alvo)
    for confirmar in (False, None, "sim", 1):
        with pytest.raises(ValueError, match="irreversível"):
            excluir_plano(banco, alvo, confirmado=confirmar)
    assert consultar_plano(banco, alvo).values == antes.values
    excluir_plano(banco, alvo, confirmado=True)
    assert [p["id"] for p in listar_planos(banco)] == [outro]
    with pytest.raises(ValueError, match="não encontrado"):
        consultar_plano(banco, alvo)
    with sqlite3.connect(banco) as conexao:
        for tabela in ("checkpoints", "writes", "nomes_planejamentos"):
            assert (
                conexao.execute(f"SELECT COUNT(*) FROM {tabela} WHERE thread_id = ?", (alvo,)).fetchone()[0]
                == 0
            )
    assert consultar_plano(banco, outro).values["materia"] == "Prática de piano"


@pytest.mark.parametrize("assunto,aprovar", [("Estatística", False), (ASSUNTO, True)])
def test_exclui_aguardando_perguntas_ou_ja_aprovado(banco, assunto, aprovar):
    from fluxo import excluir_plano

    codigo = novo_identificador()
    iniciar_plano(banco, codigo, assunto, 60)
    if aprovar:
        enviar_revisao(banco, codigo, "aprovar")
    excluir_plano(banco, codigo, confirmado=True)
    assert listar_planos(banco) == []


def test_excluir_origem_preserva_continuacao_e_contexto_copiado(banco):
    from fluxo import excluir_plano, renomear_plano

    pai, filho = novo_identificador(), novo_identificador()
    iniciar_plano(banco, pai, ASSUNTO, 60)
    renomear_plano(banco, pai, "Primeira sessão de Rust")
    filho_antes = iniciar_plano(banco, filho, "Lifetimes em Rust", 60, plano_origem=pai)
    assert filho_antes.values["contexto_anterior"]["titulo"] == "Primeira sessão de Rust"
    excluir_plano(banco, pai, confirmado=True)
    assert consultar_plano(banco, filho).values == filho_antes.values
    assert enviar_revisao(banco, filho, "aprovar").values["aprovado"]


def test_exclusao_atomica_desfaz_tudo_se_o_banco_falhar(banco):
    import sqlite3

    from fluxo import excluir_plano, renomear_plano

    codigo = novo_identificador()
    iniciar_plano(banco, codigo, ASSUNTO, 60)
    renomear_plano(banco, codigo, "Sessão preservada")
    antes = consultar_plano(banco, codigo)
    with sqlite3.connect(banco) as conexao:
        conexao.execute(
            "CREATE TRIGGER simular_falha BEFORE DELETE ON nomes_planejamentos "
            "BEGIN SELECT RAISE(ABORT, 'Falha simulada'); END;"
        )
    with pytest.raises(sqlite3.IntegrityError):
        excluir_plano(banco, codigo, confirmado=True)
    depois = consultar_plano(banco, codigo)
    assert depois.values == antes.values and depois.tasks == antes.tasks
    assert enviar_revisao(banco, codigo, "aprovar").values["aprovado"]
