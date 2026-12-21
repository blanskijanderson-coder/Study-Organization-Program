"""Esquematiza: interface local. Execute ./iniciar.sh."""

import os
import sqlite3
import unicodedata
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from fluxo import (
    consultar_plano,
    enviar_revisao,
    excluir_plano,
    iniciar_plano,
    listar_planos,
    novo_identificador,
    renomear_plano,
    responder_esclarecimento,
    tentar_geracao_novamente,
)
from ia import ErroIA
from menu_historico import ativar_menu_contextual
from regras import BLOCOS, MODOS, NIVEIS, PERCENTUAIS, ROTULOS, validar_contexto, validar_entrada

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")
BANCO = Path(os.getenv("PLANO_B_DB", str(BASE / "dados" / "planejamentos.sqlite")))
if not BANCO.is_absolute():
    BANCO = BASE / BANCO

st.set_page_config(page_title="Esquematiza · Seu próximo passo no estudo", page_icon="🌿", layout="wide")
st.markdown(
    """<style>
    .stApp { background: #f6f7f2; }
    .block-container { max-width: 1160px; padding-top: 2.5rem; padding-bottom: 2rem; }
    [data-testid="stSidebar"] { background: #edf0e7; border-right: 1px solid #dbe2d6; }
    h1, h2, h3 { color: #183e31; letter-spacing: -.025em; }
    h1.hero-title { font-family: Georgia, serif !important; font-size: clamp(2.6rem, 5vw, 4.2rem);
      line-height: 1.08; font-weight: 400; margin: .7rem 0 1.2rem; }
    .eyebrow { color: #426751; letter-spacing: .16em; font-size: .72rem; font-weight: 700; }
    .hero-subtitle { color: #5b6c5e; font-size: 1.05rem; max-width: 650px; margin-bottom: 2rem; }
    .brand { font-family: Georgia, serif; font-size: 1.8rem; color: #183e31; padding: .4rem 0; }
    .brand small { font-family: sans-serif; font-size: .65rem; letter-spacing: .12em;
      display: block; color: #657462; margin-top: .3rem; }
    .steps { display:flex; gap: .5rem; margin: .8rem 0 1.4rem; flex-wrap:wrap; }
    .step { color: #68766b; background: #e9ede4; padding: .5rem .9rem; border-radius: 5rem;
      font-size: .78rem; }
    .step.active { background: #1e614a; color: #fff; }
    .step.done { background: #dcebdd; color: #27573b; }
    .note-card { background: #e7eee0; border-radius: 1rem; padding: 1.5rem; }
    .note-card p { color: #4b624e; }
    .note-number { font: 2.5rem Georgia,serif; color: #416a4b; }
    [data-testid="stMetricValue"] { color: #1e614a; }
    [data-testid="stForm"] { background: rgba(255,255,255,.55); }
    .footer { color: #778272; font-size: .75rem; border-top:1px solid #dde4d7;
      padding-top:1rem; margin-top:2.5rem; }
    </style>""",
    unsafe_allow_html=True,
)

ERROS = (ValueError, ErroIA, sqlite3.Error)


def abrir_na_tela(identificador: str) -> None:
    st.session_state["plano_ativo"] = identificador
    st.session_state.pop("continuar_de", None)
    st.query_params["plano"] = identificador


def normalizar_busca(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.casefold()) if not unicodedata.combining(c))


def voltar_ao_inicio(continuar_de: str | None = None) -> None:
    st.session_state.pop("plano_ativo", None)
    st.query_params.pop("plano", None)
    st.session_state["continuar_de"] = continuar_de
    st.session_state["nova_versao"] = st.session_state.get("nova_versao", 0) + 1


def mensagem_erro(erro: Exception) -> str:
    if isinstance(erro, sqlite3.Error):
        return "Não foi possível acessar o arquivo de planejamentos. Confira o caminho e as permissões."
    return str(erro)


def limpar_acao_planejamento() -> None:
    st.session_state.pop("acao_planejamento", None)


def fechar_dialogo() -> None:
    limpar_acao_planejamento()
    st.rerun()


@st.dialog("Renomear planejamento", on_dismiss=limpar_acao_planejamento)
def dialogo_renomear(identificador: str) -> None:
    try:
        estado = consultar_plano(BANCO, identificador).values
    except ERROS as erro:
        st.error(mensagem_erro(erro))
        if st.button("Fechar", key="fechar_nome"):
            fechar_dialogo()
        return
    st.caption("Escolha um nome para encontrar esta sessão no histórico.")
    with st.form(f"renomear_{identificador}"):
        titulo = st.text_input(
            "Nome do planejamento",
            value=estado.get("titulo") or estado["materia"][:60],
            max_chars=60,
            key=f"nome_{identificador}",
        )
        salvar = st.form_submit_button("Salvar nome", type="primary", width="stretch")
    if salvar:
        try:
            renomear_plano(BANCO, identificador, titulo)
        except ERROS as erro:
            st.error(mensagem_erro(erro))
        else:
            st.session_state["sucesso_operacao"] = "Nome do planejamento atualizado."
            fechar_dialogo()
    if st.button("Cancelar", key="cancelar_nome", width="stretch"):
        fechar_dialogo()


@st.dialog("Excluir planejamento", on_dismiss=limpar_acao_planejamento)
def dialogo_excluir(identificador: str) -> None:
    try:
        estado = consultar_plano(BANCO, identificador).values
    except ERROS as erro:
        st.error(mensagem_erro(erro))
        if st.button("Fechar", key="fechar_exclusao"):
            fechar_dialogo()
        return
    st.write("Deseja excluir este planejamento?")
    st.write(estado.get("titulo") or estado["materia"][:60])
    st.error("Esta ação é irreversível. O planejamento e todas as suas revisões salvas serão excluídos.")
    st.caption("Outras sessões criadas a partir dele serão mantidas, com o contexto que já foi copiado.")
    cancelar, confirmar = st.columns(2)
    with cancelar:
        if st.button("Cancelar", key="cancelar_exclusao", width="stretch"):
            fechar_dialogo()
    with confirmar:
        if st.button("Excluir definitivamente", key="confirmar_exclusao", type="primary", width="stretch"):
            try:
                excluir_plano(BANCO, identificador, confirmado=True)
            except ERROS as erro:
                st.error(mensagem_erro(erro))
            else:
                if identificador in (
                    st.session_state.get("plano_ativo"),
                    st.session_state.get("continuar_de"),
                ):
                    voltar_ao_inicio()
                st.session_state["sucesso_operacao"] = "Planejamento excluído."
                fechar_dialogo()


def executar_operacao(operacao, mensagem: str) -> None:
    try:
        with st.spinner(mensagem):
            operacao()
    except ERROS as erro:
        st.session_state["erro_operacao"] = mensagem_erro(erro)
    st.rerun()


def mostrar_etapas(aprovado: bool = False, gerado: bool = False, esclarecendo: bool = False) -> None:
    fases = [
        ("01 · Planejar", "done" if gerado or esclarecendo else "active"),
        ("02 · Revisar", "done" if aprovado else "active" if gerado or esclarecendo else ""),
        ("03 · Concluir", "active" if aprovado else ""),
    ]
    st.markdown(
        '<div class="steps">'
        + "".join(f'<span class="step {classe}">{nome}</span>' for nome, classe in fases)
        + "</div>",
        unsafe_allow_html=True,
    )


def formulario_contexto(estado: dict, chave: str) -> tuple[str, str, str]:
    materia = st.text_input(
        "O que você vai estudar?",
        value=estado.get("materia", ""),
        placeholder="Ex.: intervalos de confiança para médias",
        max_chars=160,
        key=f"materia_{chave}",
        help="Seja específico: diga o tópico, a habilidade ou a dúvida que deseja trabalhar.",
    )
    nivel = st.selectbox(
        "Quanto você já sabe sobre o assunto?",
        list(NIVEIS),
        index=list(NIVEIS).index(estado.get("nivel", "inicial")),
        format_func=NIVEIS.get,
        key=f"nivel_{chave}",
    )
    detalhes = st.text_area(
        "Objetivo e detalhes do estudo",
        value=estado.get("detalhes", ""),
        max_chars=2000,
        placeholder="O que já sabe? O que quer aprender hoje? Há um autor, material ou exercício específico?",
        key=f"detalhes_{chave}",
        height=125,
        help="Quanto mais específico for o contexto, mais direcionada poderá ser a proposta. Campo opcional.",
    )
    return materia, nivel, detalhes


def mostrar_esclarecimento(estado: dict, identificador: str) -> None:
    mostrar_etapas(esclarecendo=True)
    invalido = estado["avaliacao"] == "invalido"
    if invalido:
        st.error(estado["mensagem"])
    else:
        st.info(estado["mensagem"])
    st.subheader("Vamos definir o foco", anchor=False)
    st.caption(
        "Você pode corrigir o assunto ou explicar sua intenção. Um tema incomum também pode ser válido."
    )
    rodada = estado.get("rodadas_esclarecimento", 0)
    chave = f"esclarecer_{identificador}_{estado.get('revisoes', 0)}_{rodada}"
    with st.form(chave):
        materia, nivel, detalhes = formulario_contexto(estado, chave)
        respostas = {
            pergunta: st.text_area(pergunta, max_chars=1000, key=f"resposta_{chave}_{i}")
            for i, pergunta in enumerate(estado.get("perguntas", []))
        }
        responder = st.form_submit_button("Atualizar contexto e gerar", type="primary", width="stretch")
        supor = False
        if not invalido:
            supor = st.form_submit_button("Gerar com o contexto atual", width="stretch")
            st.caption("Se preferir seguir sem responder, as suposições adotadas aparecerão no roteiro.")
    if responder or supor:
        executar_operacao(
            lambda: responder_esclarecimento(
                BANCO,
                identificador,
                respostas,
                materia=materia,
                nivel=nivel,
                detalhes=detalhes,
                permitir_suposicoes=supor,
            ),
            "Preparando uma proposta com seu contexto…",
        )


def mostrar_proposta(estado: dict, identificador: str) -> None:
    aprovado = estado.get("aprovado", False)
    mostrar_etapas(aprovado, gerado=True)
    pesos = estado.get("percentuais", PERCENTUAIS[estado["modo"]])
    anterior = estado.get("plano_anterior")
    for coluna, bloco in zip(st.columns(3), BLOCOS, strict=True):
        valor = estado["plano"][bloco]
        with coluna, st.container(border=True):
            st.metric(
                ROTULOS[bloco],
                f"{valor} min",
                delta=f"{valor - anterior[bloco]:+d} min" if anterior else None,
                delta_color="off",
            )
            st.caption(f"{pesos[bloco]}% do tempo" + (" · sem tempo reservado" if valor == 0 else ""))
    st.caption(
        f"Total: {sum(estado['plano'].values())} minutos · Modo {MODOS[estado['modo']]} · "
        f"{NIVEIS[estado.get('nivel', 'inicial')].split(' · ')[0]} · {estado.get('revisoes', 0)} alteração(ões)"
    )
    if estado.get("justificativa"):
        st.info(estado["justificativa"], icon=":material/tune:")
    esquerda, direita = st.columns([1.35, 1], gap="large")
    with esquerda:
        st.subheader("Seu roteiro de estudo", anchor=False)
        with st.container(border=True):
            st.markdown(estado["atividades"])
        if any(v == 0 for v in estado["plano"].values()):
            st.caption(
                "Blocos com zero minutos ficam para outra sessão; priorize o que couber no tempo reservado."
            )
        if estado.get("suposicoes"):
            with st.expander("Suposições da proposta"):
                for suposicao in estado["suposicoes"]:
                    st.write(suposicao)
        with st.expander("Contexto considerado"):
            st.write(estado["materia"])
            st.write(estado.get("detalhes") or "Sem detalhes adicionais.")
            for resposta in estado.get("respostas", []):
                st.write(resposta["pergunta"])
                st.caption(resposta["resposta"])
        if anterior:
            st.subheader("O que mudou", anchor=False)
            st.dataframe(
                [
                    {
                        "Bloco": ROTULOS[b],
                        "Antes (min)": anterior[b],
                        "Agora (min)": estado["plano"][b],
                        "Diferença (min)": estado["plano"][b] - anterior[b],
                    }
                    for b in BLOCOS
                ],
                hide_index=True,
                width="stretch",
            )
            if estado.get("proposta_anterior"):
                with st.expander("Comparar com o roteiro anterior"):
                    st.markdown(estado["proposta_anterior"]["atividades"])
        st.caption("Alterar tempo, modo ou contexto gera uma nova proposta de atividades e distribuição.")

    with direita:
        if aprovado:
            st.success("Plano aprovado. Sua sessão está pronta!", icon=":material/check_circle:")
            st.write(
                "O planejamento está no histórico lateral. Quando quiser avançar, prepare a próxima sessão."
            )
        else:
            st.subheader("Ajuste antes de aprovar", anchor=False)
            st.write("Confira a proposta. Você pode mudar o tempo, o modo e o foco do estudo.")
            # Preserva a identidade dos controles entre alterações da mesma sessão.
            chave = f"revisao_{identificador}"
            with st.form(chave):
                novo_tempo = st.number_input(
                    "Tempo disponível agora (min)",
                    min_value=1,
                    max_value=1440,
                    value=estado["minutos"],
                    step=1,
                    key=f"tempo_{chave}",
                )
                novo_modo = st.selectbox(
                    "Modo de estudo",
                    list(MODOS),
                    index=list(MODOS).index(estado["modo"]),
                    format_func=MODOS.get,
                    key=f"modo_{chave}",
                )
                with st.expander("Ajustar assunto, nível ou objetivo"):
                    materia, nivel, detalhes = formulario_contexto(estado, chave)
                referencias = [
                    f"{MODOS[m]}: " + "/".join(str(PERCENTUAIS[m][b]) for b in BLOCOS) for m in MODOS
                ]
                st.caption("Base — " + "; ".join(referencias) + ". A proposta adapta a base ao assunto.")
                ajustar = st.form_submit_button("Aplicar alteração", width="stretch")
                aprovar = st.form_submit_button("Aprovar plano", type="primary", width="stretch")
            if ajustar or aprovar:
                mudou = (
                    novo_tempo != estado["minutos"]
                    or novo_modo != estado["modo"]
                    or materia.strip() != estado["materia"]
                    or nivel != estado.get("nivel", "inicial")
                    or detalhes.strip() != estado.get("detalhes", "")
                )
                if aprovar and mudou:
                    st.warning("Aplique a alteração primeiro e confira o novo plano antes de aprovar.")
                elif ajustar and not mudou:
                    st.info("Altere o tempo, o modo ou o contexto para gerar uma nova proposta.")
                else:
                    executar_operacao(
                        lambda: enviar_revisao(
                            BANCO,
                            identificador,
                            "aprovar" if aprovar else "ajustar",
                            novo_tempo,
                            novo_modo,
                            materia=materia,
                            nivel=nivel,
                            detalhes=detalhes,
                        ),
                        "Salvando aprovação…" if aprovar else "Adaptando roteiro e distribuição…",
                    )
        st.divider()
        if st.button(
            "Continuar este estudo", key="continuar", icon=":material/arrow_forward:", width="stretch"
        ):
            voltar_ao_inicio(identificador)
            st.rerun()
        st.caption(
            "Cria outra sessão usando este roteiro como contexto. Informe o que estudou e o próximo objetivo."
        )


if "plano_ativo" not in st.session_state and st.query_params.get("plano"):
    st.session_state["plano_ativo"] = st.query_params["plano"]

with st.sidebar:
    st.markdown(
        '<div class="brand">Esquematiza<span style="color:#839d64">.</span>'
        "<small>UM ESTUDO LEVA AO PRÓXIMO</small></div>",
        unsafe_allow_html=True,
    )
    st.divider()
    if st.button("Novo planejamento", key="novo", width="stretch", icon=":material/add:"):
        voltar_ao_inicio()
        st.rerun()
    origem = st.radio(
        "Sugestões para novas sessões",
        ["demo", "gemini"],
        index=1 if os.getenv("PLANO_B_ORIGEM", "demo") == "gemini" else 0,
        format_func=lambda v: "Demonstração · sem API" if v == "demo" else "Gemini · IA real",
        key="origem",
    )
    st.divider()
    st.subheader("Planejamentos anteriores", anchor=False)
    busca = st.text_input("Buscar planejamento", placeholder="Busque por assunto ou título", key="busca")
    historico = []
    try:
        historico = listar_planos(BANCO)
        encontrados = [
            p
            for p in historico
            if normalizar_busca(busca) in normalizar_busca(p["titulo"] + " " + p["materia"])
        ]
        if not encontrados:
            st.caption("Nenhum planejamento encontrado." if busca else "Seus planejamentos aparecerão aqui.")
        icones = {
            "aprovado": ":material/check_circle:",
            "revisao": ":material/edit_note:",
            "esclarecimento": ":material/help:",
            "gerando": ":material/pending:",
        }
        rotulos = {
            "aprovado": "Aprovado",
            "revisao": "Em revisão",
            "esclarecimento": "Aguardando contexto",
            "gerando": "Geração pendente",
        }
        with st.container(height=350 if len(encontrados) > 5 else "content", border=False):
            for plano in encontrados:
                with st.container(horizontal=True, wrap=False, gap="small", vertical_alignment="center"):
                    if st.button(
                        plano["titulo"],
                        key=f"historico_{plano['id']}",
                        width="stretch",
                        wrap=False,
                        icon=icones.get(plano["fase"], ":material/description:"),
                        type="primary" if plano["id"] == st.session_state.get("plano_ativo") else "secondary",
                        help=f"{rotulos.get(plano['fase'], 'Salvo')} · {plano['criado_em'][:10]} · {plano['materia']}",
                    ):
                        abrir_na_tela(plano["id"])
                        st.rerun()
                    acao = st.menu_button(
                        "⋯",
                        ["renomear", "excluir"],
                        key=f"acoes_{plano['id']}",
                        type="tertiary",
                        help=f"Opções de {plano['titulo']}",
                        width="content",
                        format_func={"renomear": "Renomear", "excluir": "Excluir"}.get,
                    )
                    if acao:
                        st.session_state["acao_planejamento"] = {"acao": acao, "id": plano["id"]}
        ativar_menu_contextual([p["id"] for p in encontrados])
        st.caption("Clique com o botão direito ou em ⋯ para renomear ou excluir. Salvos neste computador.")
    except sqlite3.Error as erro:
        st.error(mensagem_erro(erro))
    with st.expander("Sobre o projeto"):
        st.write("Planejamento com revisão humana, controle de fluxo e retomada de estado.")
        st.caption("TELP · LangGraph + Python + Streamlit. Histórico local em SQLite.")

aviso = st.session_state.pop("erro_operacao", None)
if aviso:
    st.error(aviso)
sucesso = st.session_state.pop("sucesso_operacao", None)
if sucesso:
    st.success(sucesso)
identificador = st.session_state.get("plano_ativo")

if not identificador:
    st.markdown(
        '<div class="eyebrow">SEU PRÓXIMO PASSO NO ESTUDO</div>'
        '<h1 class="hero-title">Dê um foco.<br>Encontre seu caminho.</h1>'
        '<p class="hero-subtitle">Conte o que deseja aprender e o que já sabe. '
        "Revise a proposta e conecte uma sessão à próxima.</p>",
        unsafe_allow_html=True,
    )
    mostrar_etapas()
    fonte_id = st.session_state.get("continuar_de")
    fonte = None
    if fonte_id:
        try:
            fonte = consultar_plano(BANCO, fonte_id).values
            st.info(
                f"Nova sessão a partir de: {fonte.get('titulo', fonte['materia'])}. "
                "Atualize o tópico e conte o que estudou e para onde quer avançar."
            )
            with st.expander("Roteiro da sessão anterior"):
                st.markdown(fonte["atividades"])
                st.caption("Este é o roteiro planejado; ele não comprova que as atividades foram realizadas.")
        except ERROS as erro:
            st.error(mensagem_erro(erro))
            st.stop()
    esquerda, direita = st.columns([1.35, 1], gap="large")
    with esquerda:
        st.subheader("Comece pelo que quer aprender", anchor=False)
        if origem == "demo":
            st.info("Demonstração: roteiro e perguntas seguem regras locais, sem chamada à IA.")
        sem_chave = origem == "gemini" and not os.getenv("GOOGLE_API_KEY", "").strip()
        if sem_chave:
            st.warning("Para usar IA real, configure GOOGLE_API_KEY no arquivo .env e reinicie a aplicação.")
        chave = f"novo_{st.session_state.get('nova_versao', 0)}"
        with st.form(f"criar_{chave}"):
            valores = {"materia": fonte["materia"], "nivel": fonte.get("nivel", "inicial")} if fonte else {}
            materia, nivel, detalhes = formulario_contexto(valores, chave)
            minutos = st.number_input(
                "Tempo disponível (min)",
                min_value=1,
                max_value=1440,
                value=120,
                step=1,
                key=f"minutos_{chave}",
            )
            modo = st.selectbox(
                "Como você quer começar?", list(MODOS), format_func=MODOS.get, key=f"modo_{chave}"
            )
            criar = st.form_submit_button(
                "Gerar planejamento", type="primary", width="stretch", disabled=sem_chave
            )
        if criar:
            try:
                validar_entrada(materia, minutos, modo)
                validar_contexto(nivel, detalhes)
            except ERROS as erro:
                st.error(mensagem_erro(erro))
            else:
                identificador = novo_identificador()
                abrir_na_tela(identificador)
                executar_operacao(
                    lambda: iniciar_plano(
                        BANCO,
                        identificador,
                        materia,
                        minutos,
                        modo,
                        origem,
                        nivel=nivel,
                        detalhes=detalhes,
                        plano_origem=fonte_id,
                    ),
                    "Analisando o contexto do seu estudo…",
                )
    with direita:
        st.markdown(
            '<div class="note-card"><div class="eyebrow">UMA SESSÃO, TRÊS MOMENTOS</div>'
            '<p><span class="note-number">01</span><br><b>Entender</b><br>Construa uma base para o assunto.</p>'
            '<p><span class="note-number">02</span><br><b>Experimentar</b><br>Coloque uma ideia em prática.</p>'
            '<p><span class="note-number">03</span><br><b>Consolidar</b><br>Revise e escolha o próximo passo.</p>'
            "</div>",
            unsafe_allow_html=True,
        )
        st.caption(
            "Seja específico: em vez de apenas ‘estatística’, experimente ‘interpretar intervalos de "
            "confiança’. Você pode indicar autores, dificuldades e conhecimentos prévios."
        )
else:
    try:
        snapshot = consultar_plano(BANCO, identificador)
    except ERROS as erro:
        st.error(mensagem_erro(erro))
        if st.button("Voltar ao início", key="voltar_erro"):
            voltar_ao_inicio()
            st.rerun()
        st.stop()
    estado = snapshot.values
    st.markdown('<div class="eyebrow">SUA SESSÃO DE ESTUDO</div>', unsafe_allow_html=True)
    st.title(estado.get("titulo") or estado["materia"], anchor=False)
    if estado.get("titulo") != estado["materia"]:
        st.caption(estado["materia"])
    if estado["origem"] == "demo":
        st.info(
            "Demonstração · roteiro, perguntas e proporções seguem regras locais. Nenhuma IA foi chamada."
        )
    else:
        st.caption(f"Sugestões do Gemini · {estado.get('modelo', 'geração pendente')}")
    if estado.get("plano_origem"):
        if any(p["id"] == estado["plano_origem"] for p in historico):
            if st.button("Ver sessão de origem", key="ver_origem", icon=":material/history:"):
                abrir_na_tela(estado["plano_origem"])
                st.rerun()
        else:
            st.caption("A sessão de origem foi excluída. O contexto usado neste planejamento foi preservado.")
    if snapshot.next == ("gerar_atividades",):
        st.warning("A geração está pendente. Seus dados estão salvos no histórico lateral.")
        if estado.get("proposta_anterior"):
            with st.expander("Última proposta disponível · ainda não atualizada"):
                st.markdown(estado["proposta_anterior"]["atividades"])
        if st.button("Tentar gerar novamente", key="tentar", type="primary"):
            executar_operacao(lambda: tentar_geracao_novamente(BANCO, identificador), "Tentando novamente…")
    elif snapshot.next == ("esclarecer_assunto",):
        mostrar_esclarecimento(estado, identificador)
    elif estado.get("plano"):
        mostrar_proposta(estado, identificador)
    else:
        st.warning("Este planejamento ainda não possui uma proposta disponível.")

st.markdown(
    '<div class="footer">ESQUEMATIZA · Um estudo leva ao próximo. '
    "Planejamento com revisão humana e espaço para mudanças.</div>",
    unsafe_allow_html=True,
)

acao_pendente = st.session_state.get("acao_planejamento")
if acao_pendente:
    if acao_pendente["acao"] == "renomear":
        dialogo_renomear(acao_pendente["id"])
    elif acao_pendente["acao"] == "excluir":
        dialogo_excluir(acao_pendente["id"])
