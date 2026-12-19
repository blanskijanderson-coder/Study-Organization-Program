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


def test_integracao_envia_mensagens_e_extrai_texto(monkeypatch):
    import langchain_google_genai

    mensagens = []

    class ModeloSimulado:
        def __init__(self, **config):
            assert config["timeout"] == 30
            assert config["max_retries"] == 0

        def invoke(self, entrada):
            mensagens.extend(entrada)
            return SimpleNamespace(content=[{"type": "text", "text": "Sugestão de atividade"}])

    monkeypatch.setenv("GOOGLE_API_KEY", "chave-ficticia-para-teste")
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
