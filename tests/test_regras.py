import pytest

from regras import (
    BLOCOS,
    PERCENTUAIS,
    distribuir_minutos,
    validar_contexto,
    validar_entrada,
    validar_percentuais,
)


@pytest.mark.parametrize(
    "modo,pesos",
    [
        ("normal", None),
        ("emergencia", None),
        ("normal", {"teoria": 45, "pratica": 35, "revisao": 20}),
        ("emergencia", {"teoria": 10, "pratica": 70, "revisao": 20}),
    ],
)
def test_distribuicao_preserva_cada_minuto_em_todo_intervalo(modo, pesos):
    for minutos in range(1, 1441):
        plano = distribuir_minutos(minutos, modo, pesos)
        assert tuple(plano) == BLOCOS
        assert sum(plano.values()) == minutos
        assert all(type(v) is int and v >= 0 for v in plano.values())


def test_exemplos_base_e_arredondamento():
    assert distribuir_minutos(120, "normal") == {"teoria": 36, "pratica": 60, "revisao": 24}
    assert distribuir_minutos(40, "emergencia") == {"teoria": 8, "pratica": 24, "revisao": 8}
    assert distribuir_minutos(7, "normal") == {"teoria": 2, "pratica": 4, "revisao": 1}
    assert distribuir_minutos(1, "normal") == {"teoria": 0, "pratica": 1, "revisao": 0}


@pytest.mark.parametrize("minutos", [0, -10, 1.5, True, "40", None, 1441])
def test_tempo_invalido(minutos):
    with pytest.raises(ValueError):
        validar_entrada("Rust", minutos, "normal")


@pytest.mark.parametrize("materia", ["", "  ", None, "a" * 161])
def test_materia_invalida(materia):
    with pytest.raises(ValueError):
        validar_entrada(materia, 40, "normal")


def test_configuracao_modificavel_e_validada(monkeypatch):
    monkeypatch.setitem(PERCENTUAIS, "normal", {"teoria": 20, "pratica": 40, "revisao": 40})
    assert distribuir_minutos(100, "normal") == {"teoria": 20, "pratica": 40, "revisao": 40}
    monkeypatch.setitem(PERCENTUAIS, "normal", {"teoria": 20, "pratica": 40, "revisao": 20})
    with pytest.raises(ValueError, match="somar 100"):
        distribuir_minutos(100, "normal")


def test_modo_invalido():
    with pytest.raises(ValueError, match="modo"):
        distribuir_minutos(40, "outro")


@pytest.mark.parametrize(
    "pesos",
    [
        {"teoria": 20, "pratica": 60, "revisao": 10},
        {"teoria": 70, "pratica": 10, "revisao": 20},
        {"teoria": 5, "pratica": 75, "revisao": 20},
        {"teoria": True, "pratica": 79, "revisao": 20},
        {"teoria": 30, "pratica": 70},
    ],
)
def test_validacao_limita_sugestao_da_ia(pesos):
    with pytest.raises(ValueError):
        validar_percentuais(pesos, "normal")


def test_contexto_e_percentuais_validos():
    assert validar_contexto("basico", "  Já conheço escalas  ") == "Já conheço escalas"
    assert validar_percentuais({"teoria": 50, "pratica": 30, "revisao": 20}, "normal")["teoria"] == 50
    with pytest.raises(ValueError):
        validar_contexto("outro", "")
    with pytest.raises(ValueError):
        validar_contexto("basico", "a" * 2001)
