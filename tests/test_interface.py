from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fluxo import consultar_plano
from ia import ErroIA

APP = Path(__file__).resolve().parents[1] / "app_web.py"


def clicar(app, rotulo):
    next(botao for botao in app.button if botao.label == rotulo).click().run()
    assert not app.exception
    return app


def campo(app, tipo, rotulo):
    return next(item for item in getattr(app, tipo) if item.label == rotulo)


@pytest.fixture
def interface(tmp_path, monkeypatch):
    banco = tmp_path / "interface.sqlite"
    monkeypatch.setenv("PLANO_B_DB", str(banco))
    monkeypatch.setenv("PLANO_B_ORIGEM", "demo")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not app.exception
    return app, banco


def test_interface_cria_adapta_aprova_e_recupera_pelo_nome(interface):
    app, banco = interface
    campo(app, "text_input", "O que você vai estudar?").set_value("Ownership em Rust")
    campo(app, "selectbox", "Quanto você já sabe sobre o assunto?").set_value("basico")
    campo(app, "text_area", "Objetivo e detalhes do estudo").set_value("Quero praticar referências mutáveis")
    clicar(app, "Gerar planejamento")
    codigo = app.session_state["plano_ativo"]
    antes = consultar_plano(banco, codigo)
    assert [m.value for m in app.metric] == ["24 min", "72 min", "24 min"]
    app.run()
    assert consultar_plano(banco, codigo).values["revisoes"] == 0
    campo(app, "number_input", "Tempo disponível agora (min)").set_value(40)
    campo(app, "selectbox", "Modo de estudo").set_value("emergencia")
    clicar(app, "Aplicar alteração")
    assert [m.value for m in app.metric] == ["4 min", "28 min", "8 min"]
    assert consultar_plano(banco, codigo).values["atividades"] != antes.values["atividades"]
    assert len(app.dataframe) == 1
    recuperado = AppTest.from_file(str(APP), default_timeout=20).run()
    recuperado.button(key=f"historico_{codigo}").click().run()
    assert not recuperado.exception
    assert [m.value for m in recuperado.metric] == ["4 min", "28 min", "8 min"]
    clicar(recuperado, "Aprovar plano")
    assert consultar_plano(banco, codigo).values["aprovado"]
    assert any("Plano aprovado" in m.value for m in recuperado.success)
    assert not any(i.label == "Código do planejamento" for i in recuperado.text_input)


def test_interface_valida_e_exige_revisao_antes_de_aprovar(interface):
    app, banco = interface
    clicar(app, "Gerar planejamento")
    assert any("Informe a matéria" in m.value for m in app.error)
    campo(app, "text_input", "O que você vai estudar?").set_value("Coleções em Java")
    clicar(app, "Gerar planejamento")
    codigo = app.session_state["plano_ativo"]
    campo(app, "number_input", "Tempo disponível agora (min)").set_value(40)
    clicar(app, "Aprovar plano")
    assert not consultar_plano(banco, codigo).values["aprovado"]
    assert any("Aplique a alteração" in m.value for m in app.warning)


def test_interface_pergunta_e_permite_contextualizar_entrada_invalida(interface):
    app, banco = interface
    campo(app, "text_input", "O que você vai estudar?").set_value("que fome")
    clicar(app, "Gerar planejamento")
    codigo = app.session_state["plano_ativo"]
    assert any("não parece ser um tópico" in m.value for m in app.error)
    assert not app.metric
    campo(app, "text_input", "O que você vai estudar?").set_value("Estatística")
    clicar(app, "Atualizar contexto e gerar")
    # Após a correção, a preferência é prosseguir com suposições, sem ciclo de perguntas.
    assert consultar_plano(banco, codigo).values["avaliacao"] == "valido"
    clicar(app, "Novo planejamento")
    campo(app, "text_input", "O que você vai estudar?").set_value("Estatística")
    clicar(app, "Gerar planejamento")
    assert any("muitos caminhos" in m.value for m in app.info)
    pergunta = consultar_plano(banco, app.session_state["plano_ativo"]).values["perguntas"][0]
    campo(app, "text_area", pergunta).set_value("Intervalos de confiança")
    clicar(app, "Atualizar contexto e gerar")
    assert len(app.metric) == 3
    assert (
        "Intervalos de confiança"
        in consultar_plano(banco, app.session_state["plano_ativo"]).values["atividades"]
    )


def test_interface_continua_com_contexto_e_navega_entre_sessoes(interface):
    app, banco = interface
    campo(app, "text_input", "O que você vai estudar?").set_value("Análise estatística de gráficos")
    clicar(app, "Gerar planejamento")
    pai = app.session_state["plano_ativo"]
    clicar(app, "Aprovar plano")
    clicar(app, "Continuar este estudo")
    assert campo(app, "text_input", "O que você vai estudar?").value == "Análise estatística de gráficos"
    campo(app, "text_input", "O que você vai estudar?").set_value("Probabilidade empírica")
    campo(app, "text_area", "Objetivo e detalhes do estudo").set_value(
        "Já analisei gráficos; quero interpretar frequências"
    )
    clicar(app, "Gerar planejamento")
    filho = app.session_state["plano_ativo"]
    assert filho != pai
    assert consultar_plano(banco, filho).values["plano_origem"] == pai
    clicar(app, "Ver sessão de origem")
    assert app.session_state["plano_ativo"] == pai
    campo(app, "text_input", "Buscar planejamento").set_value("empirica").run()
    assert len([b for b in app.button if b.key and b.key.startswith("historico_")]) == 1
    app.button(key=f"historico_{filho}").click().run()
    assert app.session_state["plano_ativo"] == filho
    assert not app.exception


def test_falha_na_atualizacao_nao_mostra_proposta_antiga_como_atual(interface, monkeypatch):
    import fluxo

    app, banco = interface
    campo(app, "text_input", "O que você vai estudar?").set_value("Prática de piano")
    clicar(app, "Gerar planejamento")
    codigo = app.session_state["plano_ativo"]
    original = fluxo.gerar_atividades

    def falhar(*args):
        raise ErroIA("Serviço indisponível")

    monkeypatch.setattr(fluxo, "gerar_atividades", falhar)
    campo(app, "number_input", "Tempo disponível agora (min)").set_value(20)
    clicar(app, "Aplicar alteração")
    assert any("Serviço indisponível" in m.value for m in app.error)
    assert not app.metric
    assert not any(b.label == "Aprovar plano" for b in app.button)
    assert consultar_plano(banco, codigo).next == ("gerar_atividades",)
    monkeypatch.setattr(fluxo, "gerar_atividades", original)
    clicar(app, "Tentar gerar novamente")
    assert len(app.metric) == 3
    assert consultar_plano(banco, codigo).values["minutos"] == 20


def abrir_dialogo(app, codigo, acao):
    # O clique direito/⋯ é verificado no navegador. Aqui exercitamos o diálogo nativo.
    app.session_state["acao_planejamento"] = {"id": codigo, "acao": acao}
    app.run()
    assert not app.exception


def criar_sessao(app, assunto="Ownership em Rust"):
    campo(app, "text_input", "O que você vai estudar?").set_value(assunto)
    clicar(app, "Gerar planejamento")
    return app.session_state["plano_ativo"]


def test_renomeia_sem_perder_pausa_e_nome_sobrevive_a_revisao(interface):
    app, banco = interface
    codigo = criar_sessao(app)
    antes = consultar_plano(banco, codigo)
    abrir_dialogo(app, codigo, "renomear")
    campo(app, "text_input", "Nome do planejamento").set_value("Minha prática de Rust")
    clicar(app, "Salvar nome")
    assert consultar_plano(banco, codigo).tasks == antes.tasks
    assert app.button(key=f"historico_{codigo}").label == "Minha prática de Rust"
    assert any(t.value == "Minha prática de Rust" for t in app.title)
    campo(app, "number_input", "Tempo disponível agora (min)").set_value(20)
    clicar(app, "Aplicar alteração")
    assert any(t.value == "Minha prática de Rust" for t in app.title)
    clicar(app, "Aprovar plano")
    assert consultar_plano(banco, codigo).values["aprovado"]


def test_cancelar_e_nome_invalido_nao_modificam_planejamento(interface):
    app, banco = interface
    codigo = criar_sessao(app)
    antes = consultar_plano(banco, codigo)
    abrir_dialogo(app, codigo, "renomear")
    campo(app, "text_input", "Nome do planejamento").set_value("  ")
    clicar(app, "Salvar nome")
    assert any("Informe um nome" in m.value for m in app.error)
    clicar(app, "Cancelar")
    assert consultar_plano(banco, codigo).values == antes.values
    abrir_dialogo(app, codigo, "excluir")
    assert any("irreversível" in m.value for m in app.error)
    assert consultar_plano(banco, codigo).values == antes.values
    clicar(app, "Cancelar")
    assert consultar_plano(banco, codigo).values == antes.values
    assert not any(b.label == "Excluir definitivamente" for b in app.button)


def test_excluir_ativo_pede_confirmacao_e_retorna_ao_inicio(interface):
    app, banco = interface
    codigo = criar_sessao(app)
    abrir_dialogo(app, codigo, "excluir")
    assert consultar_plano(banco, codigo).values
    clicar(app, "Excluir definitivamente")
    with pytest.raises(ValueError, match="não encontrado"):
        consultar_plano(banco, codigo)
    assert "plano_ativo" not in app.session_state
    assert "plano" not in app.query_params
    assert not any(b.key == f"historico_{codigo}" for b in app.button)
    assert any(b.label == "Gerar planejamento" for b in app.button)


def test_excluir_outro_preserva_ativo_e_retira_link_para_origem(interface):
    app, banco = interface
    pai = criar_sessao(app)
    clicar(app, "Continuar este estudo")
    campo(app, "text_input", "O que você vai estudar?").set_value("Lifetimes em Rust")
    clicar(app, "Gerar planejamento")
    filho = app.session_state["plano_ativo"]
    contexto = consultar_plano(banco, filho).values["contexto_anterior"]
    abrir_dialogo(app, pai, "excluir")
    clicar(app, "Excluir definitivamente")
    assert app.session_state["plano_ativo"] == filho
    assert consultar_plano(banco, filho).values["contexto_anterior"] == contexto
    assert not any(b.label == "Ver sessão de origem" for b in app.button)
    assert any("origem foi excluída" in c.value for c in app.caption)
