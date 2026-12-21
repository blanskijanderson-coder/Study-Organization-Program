import json

import pytest

from ia import ErroIA, PedidoEstudo, RespostaIA, gerar_atividades


def proposta(**campos):
    return {
        "status": "valido",
        "titulo": "Prática de intervalos no teclado",
        "teoria": "Identifique um intervalo.",
        "pratica": "Toque e compare dois intervalos.",
        "revisao": "Identifique o som sem olhar.",
        "percentuais": {"teoria": 20, "pratica": 60, "revisao": 20},
        "justificativa": "A habilidade pede prática instrumental.",
        **campos,
    }


def simular_modelo(monkeypatch, saida=None, erro=None, conferir=None):
    import langchain_google_genai

    class ModeloSimulado:
        def __init__(self, **config):
            self.config = config

        def with_structured_output(self, schema, method):
            assert schema is RespostaIA and method == "json_schema"
            return self

        def invoke(self, entrada):
            if conferir:
                conferir(self.config, entrada)
            if erro:
                raise erro
            return saida or proposta()

    monkeypatch.setenv("GOOGLE_API_KEY", "chave-ficticia-para-teste")
    monkeypatch.setattr(langchain_google_genai, "ChatGoogleGenerativeAI", ModeloSimulado)


def test_demo_e_explicita_e_independe_de_chave(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    resposta = gerar_atividades(PedidoEstudo("Ownership em Rust", 60, "normal"), "demo")
    assert resposta.origem == "demo"
    assert "nenhuma chamada" in resposta.modelo.lower()
    assert "Ownership em Rust" in resposta.texto


@pytest.mark.parametrize("assunto", ["bom dia flor do dia", "que fome", "12345 !!!"])
def test_demo_recusa_entrada_sem_intencao_mas_permite_contextualizar(assunto):
    resposta = gerar_atividades(PedidoEstudo(assunto, 60, "normal"), "demo").resposta
    assert resposta.status == "invalido"


def test_demo_nao_bloqueia_expressao_com_objetivo_de_estudo():
    pedido = PedidoEstudo(
        "bom dia flor do dia", 60, "normal", detalhes="Analisar a rima em língua portuguesa"
    )
    assert gerar_atividades(pedido, "demo").resposta.status == "valido"


def test_demo_adapta_assunto_modo_tempo_e_nivel():
    teorico = gerar_atividades(PedidoEstudo("Filosofia de Kant", 60, "normal"), "demo").resposta
    pratico = gerar_atividades(PedidoEstudo("Acordes no teclado", 60, "normal"), "demo").resposta
    urgente = gerar_atividades(
        PedidoEstudo("Acordes no teclado", 20, "emergencia", nivel="avancado"), "demo"
    ).resposta
    assert teorico.percentuais.teoria > pratico.percentuais.teoria
    assert urgente.percentuais.pratica > pratico.percentuais.pratica
    assert urgente.pratica != pratico.pratica
    assert "20 minutos" in urgente.pratica
    assert "avançado" in urgente.pratica


def test_gemini_sem_chave(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ErroIA, match="GOOGLE_API_KEY"):
        gerar_atividades(PedidoEstudo("Rust", 60, "normal"), "gemini")


@pytest.mark.parametrize("modelo_configurado", [None, "gemini-modelo-configurado"])
def test_integracao_usa_contrato_e_todo_contexto(monkeypatch, modelo_configurado):
    def conferir(config, entrada):
        assert config["model"] == (modelo_configurado or "gemini-3.5-flash-lite")
        assert config["timeout"] == 45 and config["max_retries"] == 0
        assert config["temperature"] is None
        dados = json.loads(entrada[1].content)
        assert dados["materia"] == "Acordes no teclado"
        assert dados["minutos"] == 40 and dados["modo"] == "emergencia"
        assert dados["nivel"] == "basico" and dados["detalhes"] == "Já sei escalas"
        assert dados["respostas"][0]["resposta"] == "Acordes maiores"
        assert dados["contexto_anterior"]["materia"] == "Escalas"
        assert dados["roteiro_anterior"] == "Roteiro antes do imprevisto"
        assert dados["percentuais_base"] == {"teoria": 20, "pratica": 60, "revisao": 20}

    simular_modelo(monkeypatch, conferir=conferir)
    if modelo_configurado:
        monkeypatch.setenv("PLANO_B_MODELO", modelo_configurado)
    else:
        monkeypatch.delenv("PLANO_B_MODELO", raising=False)
    pedido = PedidoEstudo(
        "Acordes no teclado",
        40,
        "emergencia",
        "basico",
        "Já sei escalas",
        respostas=[{"pergunta": "Qual foco?", "resposta": "Acordes maiores"}],
        contexto_anterior={"materia": "Escalas"},
        roteiro_anterior="Roteiro antes do imprevisto",
    )
    resposta = gerar_atividades(pedido, "gemini")
    assert resposta.resposta.percentuais.pratica == 60
    assert "### Teoria" in resposta.texto


@pytest.mark.parametrize(
    "saida",
    [
        proposta(percentuais={"teoria": 20, "pratica": 50, "revisao": 20}),
        proposta(percentuais={"teoria": True, "pratica": 79, "revisao": 20}),
        proposta(percentuais={"teoria": 70, "pratica": 10, "revisao": 20}),
        proposta(teoria="   "),
        {"status": "esclarecer", "mensagem": "Qual foco?", "perguntas": []},
    ],
)
def test_resposta_invalida_nao_vira_plano(monkeypatch, saida):
    simular_modelo(monkeypatch, saida=saida)
    with pytest.raises(ErroIA, match="proposta incompleta"):
        gerar_atividades(PedidoEstudo("Acordes no teclado", 60, "normal"), "gemini")


def test_perguntas_do_modelo_sao_preservadas_e_nao_viram_atividades(monkeypatch):
    simular_modelo(
        monkeypatch,
        saida={
            "status": "esclarecer",
            "titulo": "Probabilidade",
            "mensagem": "Vamos definir um foco?",
            "perguntas": ["Você quer estudar probabilidade teórica ou empírica?"],
        },
    )
    resposta = gerar_atividades(PedidoEstudo("Probabilidade", 60, "normal"), "gemini").resposta
    assert resposta.status == "esclarecer"
    assert resposta.perguntas == ["Você quer estudar probabilidade teórica ou empírica?"]


def test_rejeicao_do_modelo_pode_ser_exibida_sem_roteiro_inventado(monkeypatch):
    simular_modelo(monkeypatch, saida={"status": "invalido", "mensagem": "Informe o objetivo do estudo."})
    assert gerar_atividades(PedidoEstudo("que fome", 60, "normal"), "gemini").resposta.status == "invalido"


def test_cliente_falha_sem_expor_detalhes(monkeypatch):
    simular_modelo(monkeypatch, erro=RuntimeError("credencial fictícia e detalhes internos"))
    with pytest.raises(ErroIA) as erro:
        gerar_atividades(PedidoEstudo("Rust", 60, "normal"), "gemini")
    assert "credencial" not in str(erro.value)


def test_modelo_indisponivel_orienta_corrigir_configuracao(monkeypatch):
    from langchain_core.exceptions import ModelNotFoundError

    simular_modelo(monkeypatch, erro=ModelNotFoundError("credencial fictícia"))
    with pytest.raises(ErroIA) as erro:
        gerar_atividades(PedidoEstudo("Rust", 60, "normal"), "gemini")
    assert "404" in str(erro.value) and "PLANO_B_MODELO" in str(erro.value)
    assert "credencial" not in str(erro.value)


@pytest.mark.parametrize(
    "codigo,orientacao",
    [(503, "alta demanda"), (500, "Falha temporária"), (429, "limite de uso"), (403, "recusou o acesso")],
)
def test_falha_do_servico_orienta_sem_expor_provedor(monkeypatch, codigo, orientacao):
    from langchain_google_genai.chat_models import GoogleAPIError

    simular_modelo(
        monkeypatch,
        erro=GoogleAPIError(
            codigo,
            {"error": {"code": codigo, "message": "credencial fictícia", "status": "UNAVAILABLE"}},
        ),
    )
    with pytest.raises(ErroIA) as erro:
        gerar_atividades(PedidoEstudo("Rust", 60, "normal"), "gemini")
    mensagem = str(erro.value)
    assert orientacao in mensagem
    assert "Tentar gerar novamente" in mensagem and "continuam salvos" in mensagem
    assert "credencial" not in mensagem
