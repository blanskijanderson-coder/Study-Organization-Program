"""Regras do Plano B. Este módulo não depende de IA, Streamlit ou LangGraph."""

BLOCOS = ("teoria", "pratica", "revisao")
ROTULOS = {"teoria": "Teoria", "pratica": "Prática", "revisao": "Revisão"}
PERCENTUAIS = {
    "normal": {"teoria": 30, "pratica": 50, "revisao": 20},
    "emergencia": {"teoria": 20, "pratica": 60, "revisao": 20},
}
MODOS = {"normal": "Normal", "emergencia": "Emergência"}


def validar_entrada(materia: str, minutos: int, modo: str) -> str:
    """Valida antes de chamar o grafo e devolve a matéria sem espaços extras."""
    if not isinstance(materia, str) or not materia.strip():
        raise ValueError("Informe a matéria ou o assunto que deseja estudar.")
    materia = materia.strip()
    if len(materia) > 160:
        raise ValueError("Use até 160 caracteres para a matéria.")
    if type(minutos) is not int or minutos <= 0:
        raise ValueError("O tempo deve ser um número inteiro maior que zero.")
    if minutos > 1440:
        raise ValueError("Uma sessão pode ter no máximo 1.440 minutos (24 horas).")
    if modo not in PERCENTUAIS:
        raise ValueError("Escolha o modo normal ou emergência.")
    return materia


def distribuir_minutos(minutos: int, modo: str) -> dict[str, int]:
    """Método dos maiores restos: a soma sempre preserva o total informado.

    Usamos inteiros para evitar erros de ponto flutuante. Em um empate,
    a ordem BLOCOS determina quem recebe o minuto restante primeiro.
    """
    validar_entrada("sessão", minutos, modo)
    pesos = PERCENTUAIS[modo]
    if set(pesos) != set(BLOCOS) or any(type(v) is not int or v < 0 for v in pesos.values()):
        raise ValueError("Cada bloco precisa de um percentual inteiro não negativo.")
    if sum(pesos.values()) != 100:
        raise ValueError("Os percentuais do modo devem somar 100.")

    plano = {bloco: minutos * pesos[bloco] // 100 for bloco in BLOCOS}
    faltantes = minutos - sum(plano.values())
    prioridade = sorted(BLOCOS, key=lambda bloco: -(minutos * pesos[bloco] % 100))
    for bloco in prioridade[:faltantes]:
        plano[bloco] += 1
    return plano
