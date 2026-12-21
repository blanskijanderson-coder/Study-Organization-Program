"""Atalho de clique direito para os menus nativos do histórico do Streamlit."""

import streamlit.components.v2 as componentes

# Usa as classes st-key-* documentadas pelo Streamlit, sem alterar os botões.
# A seleção e a abertura dos diálogos continuam no Python, pelo st.menu_button.
_menu_contextual = componentes.component(
    "esquematiza_menu_contextual",
    js="""
    export default function({data}) {
        const ids = new Set(data || []);
        const prefixo = "st-key-historico_";
        const abrir = (evento) => {
            if (!(evento.target instanceof Element)) return;
            const item = evento.target.closest('[class*="st-key-historico_"]');
            if (!item) return;
            const classe = Array.from(item.classList).find(c => c.startsWith(prefixo));
            const id = classe && classe.slice(prefixo.length);
            if (!ids.has(id)) return;
            const botao = document.querySelector(`.st-key-acoes_${CSS.escape(id)} button`);
            if (!botao || botao.disabled) return;
            evento.preventDefault();
            botao.focus();
            botao.click();
        };
        const teclado = (evento) => {
            if (evento.key === "ContextMenu" || (evento.shiftKey && evento.key === "F10")) abrir(evento);
        };
        document.addEventListener("contextmenu", abrir);
        document.addEventListener("keydown", teclado);
        return () => {
            document.removeEventListener("contextmenu", abrir);
            document.removeEventListener("keydown", teclado);
        };
    }
    """,
)


def ativar_menu_contextual(identificadores: list[str]) -> None:
    _menu_contextual(data=identificadores, key="atalho_menu_historico", height=0)
