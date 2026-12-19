from pathlib import Path

from streamlit.testing.v1 import AppTest

from fluxo import consultar_plano

APP = Path(__file__).resolve().parents[1] / "app_web.py"


def clicar(app, rotulo):
    next(botao for botao in app.button if botao.label == rotulo).click().run()
    assert not app.exception
    return app


def test_interface_cria_revisa_aprova_e_recupera(tmp_path, monkeypatch):
    banco = tmp_path / "interface.sqlite"
    monkeypatch.setenv("PLANO_B_DB", str(banco))
    monkeypatch.setenv("PLANO_B_ORIGEM", "demo")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert not app.exception
    app.text_input(key="materia").set_value("Ownership em Rust")
    clicar(app, "Gerar planejamento")
    codigo = app.session_state["plano_ativo"]
    assert [m.value for m in app.metric] == ["36 min", "60 min", "24 min"]

    # Uma reexecução visual não deve reiniciar o planejamento nem gerar outra revisão.
    app.run()
    assert consultar_plano(banco, codigo).values["revisoes"] == 0
    app.number_input[0].set_value(40)
    app.selectbox[0].set_value("emergencia")
    clicar(app, "Aplicar alteração")
    assert [m.value for m in app.metric] == ["8 min", "24 min", "8 min"]
    assert len(app.dataframe) == 1

    # Uma nova sessão da interface recupera o checkpoint apenas pelo código.
    recuperado = AppTest.from_file(str(APP), default_timeout=15).run()
    recuperado.text_input(key="codigo").set_value(codigo)
    clicar(recuperado, "Abrir planejamento")
    assert [m.value for m in recuperado.metric] == ["8 min", "24 min", "8 min"]
    clicar(recuperado, "Aprovar plano")
    assert consultar_plano(banco, codigo).values["aprovado"]
    assert any("Plano aprovado" in mensagem.value for mensagem in recuperado.success)


def test_interface_valida_materia_e_aprovacao_de_alteracoes(tmp_path, monkeypatch):
    banco = tmp_path / "validacao.sqlite"
    monkeypatch.setenv("PLANO_B_DB", str(banco))
    monkeypatch.setenv("PLANO_B_ORIGEM", "demo")
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    clicar(app, "Gerar planejamento")
    assert any("Informe a matéria" in mensagem.value for mensagem in app.error)
    app.text_input(key="materia").set_value("Java")
    clicar(app, "Gerar planejamento")
    codigo = app.session_state["plano_ativo"]
    app.number_input[0].set_value(40)
    clicar(app, "Aprovar plano")
    assert not consultar_plano(banco, codigo).values["aprovado"]
    assert any("Aplique a alteração" in mensagem.value for mensagem in app.warning)
