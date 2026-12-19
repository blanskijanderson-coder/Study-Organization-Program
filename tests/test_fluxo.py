import json
import subprocess
import sys
from pathlib import Path

import pytest

from fluxo import (
    consultar_plano,
    enviar_revisao,
    iniciar_plano,
    novo_identificador,
    tentar_geracao_novamente,
)
from ia import ErroIA, Sugestoes


@pytest.fixture
def banco(tmp_path):
    return tmp_path / "dados" / "teste.sqlite"


def test_interrupcao_revisoes_e_aprovacao_sem_regenerar(banco):
    chamadas = []

    def gerador(materia, origem):
        chamadas.append(materia)
        return Sugestoes("Atividades preservadas", origem, "modelo de teste")

    codigo = novo_identificador()
    inicial = iniciar_plano(banco, codigo, "Rust", 120, gerador=gerador)
    assert inicial.next == ("revisar_plano",)
    assert any(t.interrupts for t in inicial.tasks)
    assert not inicial.values["aprovado"]
    # Reenviar a criação com o mesmo ID não cria outra execução.
    iniciar_plano(banco, codigo, "Rust", 120, gerador=gerador)
    for _ in range(3):
        consultar_plano(banco, codigo)
    revisado = enviar_revisao(banco, codigo, "ajustar", 40, "emergencia", gerador=gerador)
    assert revisado.values["plano"] == {"teoria": 8, "pratica": 24, "revisao": 8}
    assert revisado.values["plano_anterior"] == inicial.values["plano"]
    assert revisado.values["revisoes"] == 1
    assert revisado.values["atividades"] == "Atividades preservadas"
    igual = enviar_revisao(banco, codigo, "ajustar", 40, "emergencia", gerador=gerador)
    assert igual.values["revisoes"] == 1
    final = enviar_revisao(banco, codigo, "aprovar", gerador=gerador)
    assert final.values["aprovado"]
    assert final.next == ()
    assert len(chamadas) == 1
    assert enviar_revisao(banco, codigo, "aprovar").values["aprovado"]
    with pytest.raises(ValueError, match="já foi aprovado"):
        enviar_revisao(banco, codigo, "ajustar", 10, "normal")


def test_retomada_real_em_outro_processo(banco):
    codigo = novo_identificador()
    iniciar_plano(banco, codigo, "Rust", 120)
    script = """
import json, sys
from fluxo import consultar_plano, enviar_revisao
banco, codigo = sys.argv[1:]
antes = consultar_plano(banco, codigo)
assert antes.values['minutos'] == 120
assert antes.next == ('revisar_plano',)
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
    assert json.loads(resultado.stdout) == {"teoria": 8, "pratica": 24, "revisao": 8}
    assert consultar_plano(banco, codigo).values["minutos"] == 40


def test_revisao_invalida_nao_altera_checkpoint(banco):
    codigo = novo_identificador()
    iniciar_plano(banco, codigo, "Rust", 120)
    for minutos, modo in [(0, "normal"), (10, "invalido")]:
        with pytest.raises(ValueError):
            enviar_revisao(banco, codigo, "ajustar", minutos, modo)
    assert consultar_plano(banco, codigo).values["minutos"] == 120
    with pytest.raises(ValueError):
        consultar_plano(banco, "outro-id")
    with pytest.raises(ValueError, match="não encontrado"):
        consultar_plano(banco, novo_identificador())


def test_percentuais_do_plano_salvo_sao_preservados(banco, monkeypatch):
    from regras import PERCENTUAIS

    codigo = novo_identificador()
    iniciar_plano(banco, codigo, "Rust", 120)
    monkeypatch.setitem(PERCENTUAIS, "normal", {"teoria": 20, "pratica": 40, "revisao": 40})
    salvo = consultar_plano(banco, codigo)
    assert salvo.values["percentuais"] == {"teoria": 30, "pratica": 50, "revisao": 20}
    revisado = enviar_revisao(banco, codigo, "ajustar", 100, "normal")
    assert revisado.values["percentuais"] == {"teoria": 20, "pratica": 40, "revisao": 40}
    assert revisado.values["plano"] == {"teoria": 20, "pratica": 40, "revisao": 40}


def test_planos_isolados(banco):
    primeiro, segundo = novo_identificador(), novo_identificador()
    iniciar_plano(banco, primeiro, "Rust", 120)
    iniciar_plano(banco, segundo, "Java", 60)
    enviar_revisao(banco, primeiro, "ajustar", 40, "emergencia")
    assert consultar_plano(banco, segundo).values["minutos"] == 60
    assert consultar_plano(banco, segundo).values["materia"] == "Java"


def test_falha_da_ia_preserva_entrada_e_permite_nova_tentativa(banco):
    codigo = novo_identificador()

    def falhar(materia, origem):
        raise ErroIA("Serviço indisponível")

    with pytest.raises(ErroIA):
        iniciar_plano(banco, codigo, "Rust", 120, gerador=falhar)
    salvo = consultar_plano(banco, codigo)
    assert salvo.values["materia"] == "Rust"
    assert "plano" not in salvo.values
    assert salvo.next == ("gerar_atividades",)
    pronto = tentar_geracao_novamente(banco, codigo)
    assert pronto.next == ("revisar_plano",)
    with pytest.raises(ValueError, match="geração pendente"):
        tentar_geracao_novamente(banco, codigo)
