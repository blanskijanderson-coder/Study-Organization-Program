"""Validações e cálculo exato de tempo do Esquematiza, sem dependência de IA."""

BLOCOS = ("teoria", "pratica", "revisao")
ROTULOS = {"teoria": "Teoria", "pratica": "Prática", "revisao": "Revisão"}
PERCENTUAIS = {
    "normal": {"teoria": 30, "pratica": 50, "revisao": 20},
    "emergencia": {"teoria": 20, "pratica": 60, "revisao": 20},
}
MODOS = {"normal": "Normal", "emergencia": "Emergência"}
NIVEIS = {
    "inicial": "Inicial · primeiro contato",
    "basico": "Básico · conheço alguns fundamentos",
    "intermediario": "Intermediário · já consigo aplicar",
    "avancado": "Avançado · quero aprofundar",
}


def validar_entrada(materia: str, minutos: int, modo: str) -> str:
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


def validar_contexto(nivel: str, detalhes: str) -> str:
    if nivel not in NIVEIS:
        raise ValueError("Escolha um nível de conhecimento válido.")
    if not isinstance(detalhes, str) or len(detalhes) > 2000:
        raise ValueError("Use até 2.000 caracteres nos detalhes do estudo.")
    return detalhes.strip()


def validar_percentuais(pesos: dict[str, int], modo: str | None = None) -> dict[str, int]:
    if not isinstance(pesos, dict) or set(pesos) != set(BLOCOS):
        raise ValueError("Informe percentuais para teoria, prática e revisão.")
    if any(type(v) is not int or v < 0 for v in pesos.values()):
        raise ValueError("Cada bloco precisa de um percentual inteiro não negativo.")
    if sum(pesos.values()) != 100:
        raise ValueError("Os percentuais devem somar 100.")
    if modo is not None:
        base = PERCENTUAIS[modo]
        if any(v < 10 for v in pesos.values()):
            raise ValueError("A sugestão deve reservar pelo menos 10% para cada bloco.")
        limites = {"teoria": 25, "pratica": 25, "revisao": 15}
        if any(abs(pesos[b] - base[b]) > limites[b] for b in BLOCOS):
            raise ValueError("A sugestão se afastou demais da proporção de referência do modo.")
    return dict(pesos)


def distribuir_minutos(minutos: int, modo: str, percentuais: dict[str, int] | None = None) -> dict[str, int]:
    """Maiores restos: preserva cada minuto; desempate segue a ordem BLOCOS."""
    validar_entrada("sessão", minutos, modo)
    pesos = validar_percentuais(PERCENTUAIS[modo] if percentuais is None else percentuais)
    plano = {bloco: minutos * pesos[bloco] // 100 for bloco in BLOCOS}
    faltantes = minutos - sum(plano.values())
    prioridade = sorted(BLOCOS, key=lambda bloco: -(minutos * pesos[bloco] % 100))
    for bloco in prioridade[:faltantes]:
        plano[bloco] += 1
    return plano
