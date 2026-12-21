# Esquematiza 🌿

Planejador de sessões de estudo com **LangGraph**, revisão humana, esclarecimento
de objetivos e continuidade entre sessões. Interface web local em **Streamlit**,
com checkpoints e histórico em **SQLite**, desenvolvida para o trabalho final de
Tópicos Especiais em Linguagens de Programação (modalidade 3).

O estudante informa assunto, nível, objetivo, tempo e modo. O Gemini pode pedir
esclarecimentos antes de sugerir uma distribuição e três atividades. O estudante
revê a proposta, ajusta as condições e aprova quando estiver satisfeito.

## Executar

Requer **Python 3.12 ou superior**, com as dependências fixadas em `requirements.txt`.
O Python 3.10 do ROS 2 não é alterado.

```bash
cd /home/janderson/Trabalhos/telp/trabalho_final
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
./iniciar.sh
```

Abra [http://localhost:8501](http://localhost:8501). Para parar, use `Ctrl+C`.
Se o ambiente já está instalado, basta `./iniciar.sh`. Os scripts limpam o
`PYTHONPATH` externo do processo, isolando as bibliotecas do ROS 2.

O **modo demonstração funciona sem internet ou chave**, com perguntas, proporções
e atividades produzidas por regras locais. A interface identifica essa limitação.
O grafo, as interrupções, o histórico e os checkpoints são reais nos dois modos.

## Gemini e configuração existente

```bash
cp .env.example .env
```

Faça essa cópia apenas se ainda não tem um `.env`. Preencha `GOOGLE_API_KEY`,
confira `PLANO_B_MODELO` e reinicie o servidor. Escolha **Gemini · IA real** na
barra lateral antes de criar uma sessão. O padrão é `gemini-3.5-flash-lite`.

O prefixo `PLANO_B_` das variáveis foi mantido por compatibilidade. Seu `.env` e o
arquivo `dados/planejamentos.sqlite` anteriores continuam válidos. O nome público
do projeto agora é **Esquematiza**. O histórico reconhece IDs antigos `pb-...` e
novos `esq-...`; a interface permite abrir os planejamentos pelo nome.

A origem é preservada ao reabrir uma sessão. Geração, esclarecimento e alterações
podem consumir novas chamadas à API. Consultar o histórico e aprovar uma proposta
não chamam o modelo. O acesso depende da conexão, permissões e cota da conta, e
pode estar sujeito à cobrança do provedor. Não há troca silenciosa por demonstração.

Se uma chamada falhar, o planejamento fica no histórico como **geração pendente**.
A tela oferece **Tentar gerar novamente**, usando o contexto já salvo. Durante uma
falha de atualização, a proposta anterior fica identificada como desatualizada e
não pode ser aprovada como se já refletisse os novos parâmetros.

- **404:** conferir o modelo e reiniciar o servidor. O antigo `gemini-2.5-flash-lite`
  pode recusar contas novas que não utilizaram a família Gemini 2.5.
- **429:** conferir cota ou aguardar liberação pelo fornecedor.
- **503:** indisponibilidade temporária, como alta demanda. Aguardar e tentar depois.

Chaves e dados locais são ignorados pelo Git. Não coloque sua chave no código.

## Como usar

1. Informe um tópico específico e o nível: **inicial, básico, intermediário ou avançado**.
2. Descreva conhecimentos prévios, dificuldades, objetivo e, se necessário, autor ou material.
3. Escolha tempo e modo e clique em **Gerar planejamento**.
4. Se o contexto estiver vago, responda às perguntas ou escolha **Gerar com o contexto atual**.
   Nesse caso, a proposta deve explicitar as suposições. Após os esclarecimentos,
   o modelo recebe a orientação de prosseguir sem um novo ciclo de perguntas.
5. Confira atividades, proporções e justificativa. Mude tempo, modo ou contexto e
   use **Aplicar alteração** para gerar uma proposta atualizada.
6. Use **Aprovar plano** para finalizar. O botão não confirma mudanças ainda não aplicadas.
7. Reabra pelo menu **Planejamentos anteriores** ou use **Continuar este estudo**.

A continuação cria uma sessão independente, com uma cópia do contexto e do roteiro
anterior. Você pode mudar o tópico e contar o que estudou e o que deseja fazer
agora. O planejamento de origem permanece intacto. O sistema não presume que uma
atividade planejada ou aprovada foi efetivamente realizada.

O histórico contém títulos resumidos sugeridos pela IA nas novas sessões Gemini.
Sessões antigas usam o assunto como nome, sem chamada automática ao modelo. Há
busca por título ou assunto. O SQLite existente mantém o histórico também depois
de encerrar o servidor; não é necessário copiar códigos nem criar uma conta.

### Renomear e excluir planejamentos

Clique com o **botão direito** no nome de uma sessão para abrir o menu de ações.
Também é possível usar o botão **⋯**, inclusive no celular, ou **Shift+F10** com
o nome focado pelo teclado.

- **Renomear:** escolha um nome de até 60 caracteres. Ele fica salvo e é mantido
  ao reabrir, revisar ou gerar novamente o roteiro. A alteração não consome IA.
- **Excluir:** abre uma confirmação com o nome da sessão e o aviso de que a ação
  é **irreversível**. Apenas **Excluir definitivamente** remove o planejamento e
  todas as suas revisões; **Cancelar**, `Esc` ou fechar a janela preservam os dados.

Excluir uma sessão mantém outras sessões derivadas dela, com o contexto já
copiado. O link para abrir a origem é substituído por um aviso quando ela foi
excluída. Se a sessão aberta for excluída, a interface retorna ao formulário inicial.

## As funcionalidades do LangGraph

```mermaid
flowchart TD
    S[START] --> A[gerar_atividades]
    A -->|contexto suficiente| B[calcular_plano]
    A -->|vago ou sem intenção clara| E[esclarecer_assunto: interrupt]
    E -->|contexto informado| A
    B --> C[revisar_plano: interrupt]
    C -->|ajustar condições| A
    C -->|aprovar| D[END]
```

- **Controle de fluxo:** quatro nós e arestas condicionais conduzem a esclarecimento,
  cálculo, nova geração ou finalização.
- **Revisão humana:** `interrupt()` pausa a execução em dois momentos; a interface
  retoma com `Command(resume=...)` após uma escolha do estudante.
- **Persistência e retomada:** `SqliteSaver` salva o estado por `thread_id`. O menu
  encontra os planejamentos no mesmo banco, inclusive após reiniciar o processo.

O nó interrompido recomeça ao retomar. Por isso, as chamadas à IA ficam em outro
nó. Reabrir um plano, atualizar visualmente a página ou aprovar não gera o roteiro
outra vez. Já uma alteração efetiva retorna ao nó de geração e depois ao cálculo.

## Distribuição de tempo

| Referência do modo | Teoria | Prática | Revisão |
| --- | ---: | ---: | ---: |
| Normal | 30% | 50% | 20% |
| Emergência | 20% | 60% | 20% |

Essas proporções são **pontos de partida**, não a distribuição fixa de todo tema.
O Gemini analisa assunto, nível, foco e modo e retorna percentuais e justificativa.
Uma sessão instrumental pode priorizar prática; uma leitura conceitual, teoria.

A aplicação valida a saída com Pydantic e regras Python: inteiros, soma 100, mínimo
10% por bloco e variação máxima de 25 pontos em teoria/prática e 15 em revisão,
comparada à referência. Respostas que descumprem o contrato não viram propostas
aprováveis. Esses limites são escolhas demonstrativas, não critérios pedagógicos
validados. As bases ficam em `regras.py` e são enviadas ao modelo em cada pedido.

O Python calcula os minutos pelo **método dos maiores restos**, preservando o total
informado de 1 a 1.440 minutos. Para tempos mínimos, alguns blocos podem receber
zero minutos e ficam explicitamente adiados na interface. A IA sugere o escopo das
atividades considerando o tempo total; os textos não fixam tempos conflitantes.

Na demonstração, regras explícitas escolhem um perfil mais conceitual ou prático.
Exemplo reproduzível: **ownership em Rust**, 120 minutos normal → **24 / 72 / 24**;
40 minutos emergência → **4 / 28 / 8**, com texto adaptado. Esses números não devem
ser apresentados como resultado obrigatório de uma chamada real ao Gemini.

## Assuntos vagos e entradas sem intenção de estudo

A análise considera todos os campos. Saudações soltas ou desabafos como **“que fome”**
não devem gerar um roteiro inventado. A tela exibe a explicação e permite corrigir
o assunto ou contextualizá-lo. Uma expressão aparentemente estranha pode ser um
objeto válido de linguística, literatura ou outra área; por isso, não há uma lista
de assuntos proibidos na integração Gemini.

Em dúvida, a orientação ao modelo é **perguntar em vez de rejeitar**. Temas amplos
podem gerar até três perguntas específicas. Não é possível garantir classificação
sem erros: o estudante pode fornecer mais contexto, e a avaliação depende do modelo.
A demonstração usa apenas alguns exemplos exatos e regras simples, não um filtro
semântico completo. O sistema não verifica fontes ou correção acadêmica das sugestões.

## Roteiro de apresentação

1. Em demonstração, criar **ownership em Rust**, nível básico, 120 minutos normal.
2. Mostrar atividades, proporções adaptadas, justificativa e pausa para revisão.
3. Mudar para 40 minutos emergência e aplicar. Comparar **texto e minutos** com o anterior.
4. Encerrar e reiniciar o servidor; abrir a sessão pelo nome no histórico.
5. Aprovar e usar **Continuar este estudo**, informando um próximo tópico.
6. Criar **Estatística** sem detalhes para demonstrar o esclarecimento.
7. Testar **que fome**, corrigindo depois o contexto para um assunto de estudo.

Para demonstrar a interpretação semântica e as perguntas geradas por IA, selecionar
Gemini e repetir com outros temas. O modo offline garante apenas os exemplos das
regras de demonstração. Fechar uma aba sozinho não comprova persistência do processo.

## Organização e decisões de arquitetura

| Arquivo | Responsabilidade |
| --- | --- |
| `regras.py` | Limites, entradas, referências e cálculo exato dos minutos. |
| `ia.py` | Pedido contextual, contrato Pydantic, demonstração, Gemini e erros seguros. |
| `fluxo.py` | Estado, quatro nós, transições, retomada, contexto anterior e listagem. |
| `app_web.py` | Formulários, histórico, esclarecimentos, revisão e comparação visual. |
| `menu_historico.py` | Atalho de clique direito/teclado para o menu nativo do histórico. |
| `tests/` | Regras, contrato, fluxo, compatibilidade, recuperação e interface. |

É uma aplicação local em um único processo, organizada por responsabilidade.
Streamlit permite manter a interface em Python; SQLite evita configurar outro
servidor; LangGraph coordena as pausas e retomadas. A IA propõe atividades e pesos,
e funções determinísticas validam o contrato e preservam cada minuto.

`TypedDict` documenta o estado do grafo, mas não valida entradas em execução. Essa
validação fica nas funções de serviço e nos modelos Pydantic da resposta da IA.
A injeção de um gerador permite testar falhas e transições sem consumir a API.

Os nomes escolhidos pelo estudante ficam na tabela `nomes_planejamentos`, no
mesmo SQLite, separados do estado de execução. Atualizar o checkpoint apenas
para trocar um título removeria o `interrupt` pendente. Essa separação mantém a
revisão e a retomada intactas. A exclusão usa uma transação que remove checkpoints,
escritas pendentes e nome; uma falha desfaz toda a operação. O acesso às tabelas
`checkpoints`/`writes` corresponde à versão fixada de `SqliteSaver` (3.2).

O menu é o `st.menu_button` nativo; um componente v2 pequeno encaminha o clique
direito e `Shift+F10` para ele, pelas classes `st-key-*` documentadas pelo Streamlit.
Os diálogos são nativos (`st.dialog`) e os títulos não são interpolados em JavaScript.

Não há autenticação: o histórico é compartilhado entre acessos a esta instalação
local. Os IDs identificam estados e não são senhas. Uso público com múltiplos
usuários exigiria controle de acesso e outra avaliação de armazenamento/concorrência.

## LangSmith opcional

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=sua-chave
LANGSMITH_PROJECT=telp-esquematiza
```

Configure no `.env`, reinicie e inspecione o projeto no painel do LangSmith.
O tracing envia registros ao serviço externo e fica desligado por padrão.
Ele não substitui o SQLite nem avalia automaticamente a qualidade pedagógica.
Essa integração depende de credenciais próprias.

## Testar

```bash
python -m pip install -r requirements-dev.txt
./testar.sh
```

Os testes verificam a soma dos minutos em todo o intervalo permitido, perguntas,
validação contextual, regeneração, aprovação sem nova chamada, falhas recuperáveis,
continuação sem modificar a origem, histórico, checkpoints antigos e recuperação
em outro processo Python. `Streamlit AppTest` verifica os formulários e a navegação.
Também verificam renomeação durante as diferentes pausas, preservação do nome,
cancelamento, exclusão confirmada, isolamento das sessões e reversão da transação
se houver uma falha durante a exclusão. O clique direito é verificado no navegador.
A integração Gemini é simulada na suíte, sem depender de rede ou credenciais.
Uma verificação real usa a API da conta e é separada dos testes automatizados.

## Referências

- [LangGraph: interrupções](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [LangGraph: persistência](https://docs.langchain.com/oss/python/langgraph/persistence)
- [LangChain: Gemini e saída estruturada](https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai)
- [Streamlit: formulários](https://docs.streamlit.io/develop/concepts/architecture/forms)
- [Streamlit: menus](https://docs.streamlit.io/develop/api-reference/widgets/st.menu_button)
- [Streamlit: diálogos](https://docs.streamlit.io/develop/api-reference/execution-flow/st.dialog)
- [Streamlit: componentes v2](https://docs.streamlit.io/develop/api-reference/custom-components/st.components.v2.component)
- [LangSmith: observabilidade](https://docs.langchain.com/langsmith/observability)
