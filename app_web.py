"""Interface local. Execute: streamlit run app_web.py"""

import os
import sqlite3
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from fluxo import (
    consultar_plano,
    enviar_revisao,
    iniciar_plano,
    novo_identificador,
    tentar_geracao_novamente,
)
from ia import ErroIA
from regras import BLOCOS, MODOS, PERCENTUAIS, ROTULOS, validar_entrada

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")
BANCO = Path(os.getenv("PLANO_B_DB", str(BASE / "dados" / "planejamentos.sqlite")))
if not BANCO.is_absolute():
    BANCO = BASE / BANCO

st.set_page_config(page_title="Plano B · Estude com espaço para mudar", page_icon="🌿", layout="wide")
st.markdown(
    """<style>
    .stApp { background: #f6f7f2; }
    .block-container { max-width: 1160px; padding-top: 2.5rem; padding-bottom: 2rem; }
    [data-testid="stSidebar"] { background: #edf0e7; border-right: 1px solid #dbe2d6; }
    h1, h2, h3 { color: #183e31; letter-spacing: -.025em; }
    h1.hero-title { font-family: Georgia, serif !important; font-size: clamp(2.6rem, 5vw, 4.2rem);
      line-height: 1.08; font-weight: 400; margin: .7rem 0 1.2rem; }
    .eyebrow { color: #426751; letter-spacing: .16em; font-size: .72rem; font-weight: 700; }
    .hero-subtitle { color: #5b6c5e; font-size: 1.05rem; max-width: 610px; margin-bottom: 2rem; }
    .brand { font-family: Georgia, serif; font-size: 2rem; color: #183e31; padding: .4rem 0; }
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


def abrir_na_tela(identificador: str) -> None:
    st.session_state["plano_ativo"] = identificador
    st.query_params["plano"] = identificador


def voltar_ao_inicio() -> None:
    st.session_state.pop("plano_ativo", None)
    st.query_params.pop("plano", None)


def mostrar_erro(erro: Exception) -> None:
    if isinstance(erro, sqlite3.Error):
        st.error("Não foi possível acessar o arquivo de planejamentos. Confira o caminho e as permissões.")
    else:
        st.error(str(erro))


def mostrar_etapas(aprovado: bool = False, gerado: bool = False) -> None:
    fases = [
        ("01 · Planejar", "done" if gerado else "active"),
        ("02 · Revisar", "done" if aprovado else "active" if gerado else ""),
        ("03 · Concluir", "active" if aprovado else ""),
    ]
    st.markdown(
        '<div class="steps">'
        + "".join(f'<span class="step {classe}">{nome}</span>' for nome, classe in fases)
        + "</div>",
        unsafe_allow_html=True,
    )


if "plano_ativo" not in st.session_state and st.query_params.get("plano"):
    st.session_state["plano_ativo"] = st.query_params["plano"]

with st.sidebar:
    st.markdown(
        '<div class="brand">plano b<span style="color:#839d64">.</span>'
        "<small>ESPAÇO PARA RECOMEÇAR</small></div>",
        unsafe_allow_html=True,
    )
    st.divider()
    if st.button("Novo planejamento", key="novo", width="stretch", icon=":material/add:"):
        voltar_ao_inicio()
        st.rerun()
    st.caption("ATIVIDADES PARA NOVAS SESSÕES")
    origem = st.radio(
        "Origem das sugestões",
        ["demo", "gemini"],
        index=1 if os.getenv("PLANO_B_ORIGEM", "demo") == "gemini" else 0,
        format_func=lambda valor: "Demonstração · sem API" if valor == "demo" else "Gemini · IA real",
        key="origem",
        label_visibility="collapsed",
    )
    st.caption("A origem de uma sessão salva é preservada ao continuar.")
    st.divider()
    st.subheader("Continuar de onde parou", anchor=False)
    with st.form("abrir_plano"):
        codigo = st.text_input("Código do planejamento", placeholder="pb-012345abcdef", key="codigo")
        if st.form_submit_button("Abrir planejamento", width="stretch"):
            try:
                codigo = codigo.strip().lower()
                consultar_plano(BANCO, codigo)
                abrir_na_tela(codigo)
                st.rerun()
            except (ValueError, sqlite3.Error) as erro:
                mostrar_erro(erro)
    with st.expander("Sobre o projeto"):
        st.write("Planejamento com revisão humana, controle de fluxo e retomada de estado.")
        st.caption("TELP · LangGraph + Python + Streamlit. Os planos ficam neste computador.")

identificador = st.session_state.get("plano_ativo")

if not identificador:
    st.markdown(
        '<div class="eyebrow">ESTUDO POSSÍVEL, MESMO COM IMPREVISTOS</div>'
        '<h1 class="hero-title">Seu tempo mudou.<br>O plano acompanha.</h1>'
        '<p class="hero-subtitle">Organize uma sessão de estudo, revise a proposta '
        "e ajuste o caminho quando a rotina pedir um plano B.</p>",
        unsafe_allow_html=True,
    )
    mostrar_etapas()
    esquerda, direita = st.columns([1.35, 1], gap="large")
    with esquerda:
        st.subheader("Comece pelo que cabe hoje", anchor=False)
        if origem == "demo":
            st.info("Modo demonstração: atividades predefinidas, sem chamada à IA.", icon=":material/info:")
        sem_chave = origem == "gemini" and not os.getenv("GOOGLE_API_KEY", "").strip()
        if sem_chave:
            st.warning("Para usar IA real, configure GOOGLE_API_KEY no arquivo .env e reinicie a aplicação.")
        with st.form("criar_plano"):
            materia = st.text_input(
                "O que você vai estudar?", placeholder="Ex.: ownership em Rust", max_chars=160, key="materia"
            )
            minutos = st.number_input(
                "Tempo disponível (min)", min_value=1, max_value=1440, value=120, step=1, key="minutos"
            )
            modo = st.selectbox("Como você quer começar?", list(MODOS), format_func=MODOS.get, key="modo")
            criar = st.form_submit_button(
                "Gerar planejamento", type="primary", width="stretch", disabled=sem_chave
            )
        if criar:
            try:
                validar_entrada(materia, minutos, modo)
                identificador = novo_identificador()
                abrir_na_tela(identificador)
                with st.spinner("Preparando suas atividades…"):
                    iniciar_plano(BANCO, identificador, materia, minutos, modo, origem)
            except (ValueError, ErroIA, sqlite3.Error) as erro:
                if identificador:
                    st.session_state["erro_operacao"] = (
                        str(erro)
                        if not isinstance(erro, sqlite3.Error)
                        else "Falha ao salvar o planejamento. Confira o acesso ao banco."
                    )
                else:
                    mostrar_erro(erro)
            if identificador:
                st.rerun()
    with direita:
        st.markdown(
            '<div class="note-card"><div class="eyebrow">UMA SESSÃO, TRÊS MOMENTOS</div>'
            '<p><span class="note-number">01</span><br><b>Entender</b><br>Uma base para o assunto.</p>'
            '<p><span class="note-number">02</span><br><b>Experimentar</b><br>Aprender fazendo.</p>'
            '<p><span class="note-number">03</span><br><b>Consolidar</b><br>Relembrar sem consultar.</p>'
            "</div>",
            unsafe_allow_html=True,
        )
        st.caption(
            "Surgiu um imprevisto? O modo emergência reserva uma proporção maior para a prática. "
            "Você revisa tudo antes de aprovar."
        )
else:
    aviso = st.session_state.pop("erro_operacao", None)
    if aviso:
        st.error(aviso)
    try:
        snapshot = consultar_plano(BANCO, identificador)
    except (ValueError, sqlite3.Error) as erro:
        mostrar_erro(erro)
        if st.button("Voltar ao início", key="voltar_erro"):
            voltar_ao_inicio()
            st.rerun()
        st.stop()
    estado = snapshot.values
    st.markdown('<div class="eyebrow">SUA SESSÃO DE ESTUDO</div>', unsafe_allow_html=True)
    st.title(estado["materia"], anchor=False)
    st.caption("Guarde este código ou o endereço da página para continuar depois.")
    st.code(identificador, language=None)

    if "plano" not in estado:
        st.warning("A geração das atividades está pendente. Seus dados de entrada foram salvos.")
        st.caption(
            "Corrija a configuração da IA e tente novamente, ou inicie outro planejamento em demonstração."
        )
        if st.button("Tentar gerar novamente", key="tentar", type="primary"):
            try:
                with st.spinner("Tentando novamente…"):
                    tentar_geracao_novamente(BANCO, identificador)
                st.rerun()
            except (ValueError, ErroIA, sqlite3.Error) as erro:
                mostrar_erro(erro)
        st.stop()

    aprovado = estado["aprovado"]
    mostrar_etapas(aprovado, gerado=True)
    if estado["origem"] == "demo":
        st.info("Demonstração · as atividades abaixo são predefinidas. Nenhuma IA foi chamada.")
    else:
        st.caption(f"Atividades sugeridas pelo Gemini · {estado['modelo']}")

    colunas = st.columns(3)
    anterior = estado.get("plano_anterior")
    for coluna, bloco in zip(colunas, BLOCOS, strict=True):
        valor = estado["plano"][bloco]
        with coluna, st.container(border=True):
            delta = f"{valor - anterior[bloco]:+d} min" if anterior else None
            st.metric(ROTULOS[bloco], f"{valor} min", delta=delta, delta_color="off")
            st.caption(
                f"{estado.get('percentuais', PERCENTUAIS[estado['modo']])[bloco]}% do tempo · "
                + ("sem tempo reservado" if valor == 0 else "tempo reservado")
            )
    st.caption(
        f"Total: {sum(estado['plano'].values())} minutos · Modo {MODOS[estado['modo']]} · "
        f"{estado['revisoes']} alteração(ões)"
    )

    esquerda, direita = st.columns([1.35, 1], gap="large")
    with esquerda:
        st.subheader("Seu roteiro de estudo", anchor=False)
        with st.container(border=True):
            st.markdown(estado["atividades"])
        if anterior:
            st.subheader("O que mudou", anchor=False)
            linhas = [
                {
                    "Bloco": ROTULOS[b],
                    "Antes (min)": anterior[b],
                    "Agora (min)": estado["plano"][b],
                    "Diferença (min)": estado["plano"][b] - anterior[b],
                }
                for b in BLOCOS
            ]
            st.dataframe(linhas, hide_index=True, width="stretch")
        st.caption(
            "Ao mudar o tempo, as atividades permanecem e seus minutos são redistribuídos. "
            "Adapte a profundidade do exercício ao tempo reservado."
        )

    with direita:
        if aprovado:
            st.success("Plano aprovado. Sua sessão está pronta!", icon=":material/check_circle:")
            st.write(
                "Este planejamento foi finalizado e está salvo. "
                "Use **Novo planejamento** para preparar outra sessão."
            )
        else:
            st.subheader("O plano precisa caber em você", anchor=False)
            st.write("Aprove a proposta ou ajuste o tempo disponível. A decisão é sua.")
            revisao = f"{identificador}_{estado['revisoes']}"
            with st.form(f"revisao_{revisao}"):
                novo_tempo = st.number_input(
                    "Tempo disponível agora (min)",
                    min_value=1,
                    max_value=1440,
                    value=estado["minutos"],
                    step=1,
                    key=f"tempo_{revisao}",
                )
                novo_modo = st.selectbox(
                    "Distribuição do tempo",
                    list(MODOS),
                    index=list(MODOS).index(estado["modo"]),
                    format_func=MODOS.get,
                    key=f"modo_{revisao}",
                )
                proporcoes = [
                    f"{MODOS[m]}: " + " / ".join(str(PERCENTUAIS[m][b]) for b in BLOCOS) + "%" for m in MODOS
                ]
                st.caption(". ".join(proporcoes) + ".")
                ajustar = st.form_submit_button("Aplicar alteração", width="stretch")
                aprovar = st.form_submit_button("Aprovar plano", type="primary", width="stretch")
            if ajustar or aprovar:
                mudou = novo_tempo != estado["minutos"] or novo_modo != estado["modo"]
                if aprovar and mudou:
                    st.warning("Aplique a alteração primeiro e confira o novo plano antes de aprovar.")
                elif ajustar and not mudou:
                    st.info("O tempo e o modo já são estes. Altere um deles para recalcular.")
                else:
                    try:
                        enviar_revisao(
                            BANCO, identificador, "aprovar" if aprovar else "ajustar", novo_tempo, novo_modo
                        )
                        st.rerun()
                    except (ValueError, ErroIA, sqlite3.Error) as erro:
                        mostrar_erro(erro)
            st.caption("Sua proposta já está salva. Você pode fechar a aplicação e continuar pelo código.")

st.markdown(
    '<div class="footer">PLANO B · Uma etapa de cada vez. '
    "Planejamento com revisão humana e espaço para imprevistos.</div>",
    unsafe_allow_html=True,
)
