from types import SimpleNamespace

import pytest

from ia import ErroIA, gerar_atividades


def test_demo_e_explicita_e_independe_de_chave(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    resposta = gerar_atividades("Rust", "demo")
    assert resposta.origem == "demo"
    assert "nenhuma chamada" in resposta.modelo.lower()
    assert "Rust" in resposta.texto


def test_gemini_sem_chave(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ErroIA, match="GOOGLE_API_KEY"):
        gerar_atividades("Rust", "gemini")


@pytest.mark.parametrize("modelo_configurado", [None, "gemini-modelo-configurado"])
def test_integracao_envia_mensagens_e_extrai_texto(monkeypatch, modelo_configurado):
    import langchain_google_genai

    mensagens = []

    class ModeloSimulado:
        def __init__(self, **config):
            assert config["timeout"] == 30
            assert config["max_retries"] == 0
            assert config["model"] == (modelo_configurado or "gemini-3.5-flash-lite")
            assert config["temperature"] is None

        def invoke(self, entrada):
            mensagens.extend(entrada)
            return SimpleNamespace(content=[{"type": "text", "text": "Sugestão de atividade"}])

    monkeypatch.setenv("GOOGLE_API_KEY", "chave-ficticia-para-teste")
    if modelo_configurado is None:
        monkeypatch.delenv("PLANO_B_MODELO", raising=False)
    else:
        monkeypatch.setenv("PLANO_B_MODELO", modelo_configurado)
    monkeypatch.setattr(langchain_google_genai, "ChatGoogleGenerativeAI", ModeloSimulado)
    assert gerar_atividades("Rust", "gemini").texto == "Sugestão de atividade"
    assert len(mensagens) == 2
    assert "Rust" in mensagens[1].content


def test_falha_nao_expoe_detalhes_do_provedor(monkeypatch):
    import langchain_google_genai

    def falhar(**config):
        raise RuntimeError("Detalhe interno e credencial fictícia")

    monkeypatch.setenv("GOOGLE_API_KEY", "chave-ficticia-para-teste")
    monkeypatch.setattr(langchain_google_genai, "ChatGoogleGenerativeAI", falhar)
    with pytest.raises(ErroIA) as erro:
        gerar_atividades("Rust", "gemini")
    assert "credencial" not in str(erro.value)


def test_modelo_indisponivel_orienta_corrigir_configuracao_sem_expor_provedor(monkeypatch):
    import langchain_google_genai
    from langchain_core.exceptions import ModelNotFoundError

    def falhar(**config):
        raise ModelNotFoundError("Detalhe interno e credencial fictícia")

    monkeypatch.setenv("GOOGLE_API_KEY", "chave-ficticia-para-teste")
    monkeypatch.setattr(langchain_google_genai, "ChatGoogleGenerativeAI", falhar)
    with pytest.raises(ErroIA) as erro:
        gerar_atividades("Rust", "gemini")
    mensagem = str(erro.value)
    assert "404" in mensagem
    assert "PLANO_B_MODELO" in mensagem
    assert "Tentar gerar novamente" in mensagem
    assert "credencial" not in mensagem


@pytest.mark.parametrize("codigo,orientacao", [(503, "alta demanda"), (500, "Falha temporária")])
def test_falha_do_servico_orienta_tentar_novamente_sem_expor_provedor(monkeypatch, codigo, orientacao):
    import langchain_google_genai
    from langchain_google_genai.chat_models import GoogleAPIError

    def falhar(**config):
        raise GoogleAPIError(
            codigo,
            {"error": {"code": codigo, "message": "credencial fictícia", "status": "UNAVAILABLE"}},
        )

    monkeypatch.setenv("GOOGLE_API_KEY", "chave-ficticia-para-teste")
    monkeypatch.setattr(langchain_google_genai, "ChatGoogleGenerativeAI", falhar)
    with pytest.raises(ErroIA) as erro:
        gerar_atividades("Rust", "gemini")
    mensagem = str(erro.value)
    assert orientacao in mensagem
    assert "Tentar gerar novamente" in mensagem
    assert "continuam salvos" in mensagem
    assert "credencial" not in mensagem
