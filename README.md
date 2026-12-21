# Plano B 🌿

Planejador de sessões de estudo com **LangGraph**, revisão humana e persistência em
SQLite. Interface web local em **Streamlit**, desenvolvida para o trabalho final de
Tópicos Especiais em Linguagens de Programação (modalidade 3).

O estudante escolhe um assunto e o tempo disponível. O sistema sugere atividades,
distribui os minutos e **pausa de verdade no grafo** para aguardar uma decisão.
Quando surge um imprevisto, o estudante altera a disponibilidade, confere a
comparação entre os planos e decide quando aprovar.

## Executar localmente

Requer **Python 3.12 ou superior** para as versões fixadas em `requirements.txt`.
Python 3.12 foi usado na verificação. O Python 3.10 usado pelo ROS 2 não é alterado.

```bash
cd /home/janderson/Trabalhos/telp/trabalho_final
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
./iniciar.sh
```

Abra [http://localhost:8501](http://localhost:8501). Para interromper o servidor,
use `Ctrl+C`. A configuração restringe o acesso à própria máquina.

O **modo demonstração funciona sem chave e sem internet**, com atividades
predefinidas claramente identificadas na interface. Ele usa o grafo e o SQLite
reais. Não representa uma chamada a um modelo de IA.

Se o ambiente virtual já existe e as dependências foram instaladas, basta
`./iniciar.sh`. O script também isola o projeto de um `PYTHONPATH` externo, como o
carregado por terminais do ROS 2, sem alterar a instalação do ROS.

## Usar IA real com Gemini

```bash
cp .env.example .env
```

Preencha `GOOGLE_API_KEY` no `.env`, confira o identificador de modelo em
`PLANO_B_MODELO` e reinicie o servidor. Na barra lateral, escolha **Gemini · IA real**
antes de gerar um novo planejamento. O serviço depende de conexão, acesso ao
modelo e limites da conta; podem existir cobranças do fornecedor.

A origem fica registrada em cada planejamento. Abrir uma sessão existente não
troca suas atividades por uma nova geração. Se a chamada falhar, a entrada fica
salva e a tela oferece **Tentar gerar novamente**. Não há troca silenciosa de IA
real por demonstração.

O modelo padrão é `gemini-3.5-flash-lite`. Se o Google retornar erro 404 por modelo
indisponível, atualize `PLANO_B_MODELO` no `.env`, reinicie o servidor e clique em
**Tentar gerar novamente** no planejamento pendente. O modelo anterior,
`gemini-2.5-flash-lite`, exige uso prévio da família Gemini 2.5 e pode recusar
contas novas.

O erro 503 indica indisponibilidade temporária do serviço, como alta demanda no
Google. Aguarde alguns instantes e use **Tentar gerar novamente**. A entrada
continua salva no mesmo planejamento e não é necessário trocar a chave por esse erro.

## As três funcionalidades

1. **Controle de fluxo:** três nós e uma aresta condicional decidem entre
   finalizar e recalcular.
2. **Revisão humana:** `interrupt()` suspende a execução; a interface envia a
   decisão com `Command(resume=...)`.
3. **Persistência e retomada:** um `SqliteSaver` mantém os checkpoints em
   `dados/planejamentos.sqlite`, identificados por `thread_id`.

```mermaid
flowchart TD
    A[gerar_atividades] --> B[calcular_plano]
    B --> C[revisar_plano: interrupt]
    C -->|ajustar| B
    C -->|aprovar| D[END]
```

O nó de revisão recomeça ao ser retomado. Por isso, a chamada ao modelo e o cálculo
ficam em nós separados: reabrir ou revisar não gera as atividades novamente.
O SQLite guarda o estado durável; `st.session_state` guarda apenas o identificador
ativo da interface. A URL também contém esse código, facilitando recarregar a página.

## Distribuição e limites

| Modo | Teoria | Prática | Revisão |
| --- | ---: | ---: | ---: |
| Normal | 30% | 50% | 20% |
| Emergência | 20% | 60% | 20% |

`regras.py` contém as constantes `PERCENTUAIS`. Para mudar o comportamento,
altere os valores mantendo inteiros não negativos com soma 100.

O cálculo usa o método dos maiores restos para preservar cada minuto, com
desempate pela ordem teoria, prática e revisão. Exemplos:

- 120 minutos, normal: **36 / 60 / 24**.
- 40 minutos, emergência: **8 / 24 / 8**.
- 7 minutos, normal: **2 / 4 / 1**.
- 1 minuto, normal: **0 / 1 / 0**; blocos sem tempo são indicados.

A sessão aceita de 1 a 1.440 minutos e um assunto de até 160 caracteres. Ao revisar,
as atividades permanecem e apenas seus minutos mudam. A aplicação não garante a
adequação pedagógica das sugestões nem acompanha o estudo efetivamente realizado.
O modo emergência é uma regra demonstrativa, não um método de aprendizagem validado.

## Roteiro para a apresentação

1. Criar uma sessão de **ownership em Rust**, com 120 minutos, no modo normal.
2. Mostrar as atividades, os três blocos e o código do planejamento.
3. Copiar o código; encerrar o servidor com `Ctrl+C` enquanto aguarda revisão.
4. Iniciar o servidor novamente e abrir o planejamento pelo código ou URL.
5. Informar 40 minutos e escolher emergência. Clicar **Aplicar alteração**.
6. Conferir **8 / 24 / 8** e a tabela anterior/atual.
7. Clicar **Aprovar plano** e mostrar o estado finalizado.
8. Criar outra sessão para experimentar tempo curto ou assunto em branco.

Fechar apenas a aba não comprova persistência após encerramento do processo.
Mudar os campos também não altera o plano até clicar **Aplicar alteração**.
A aprovação exige que os campos correspondam à proposta exibida.

## Onde explicar ou alterar o código

| Arquivo | Responsabilidade |
| --- | --- |
| `regras.py` | Entradas, percentuais e cálculo dos minutos. |
| `ia.py` | Demonstração, configuração e chamada única ao Gemini. |
| `fluxo.py` | Estado, três nós, decisões, interrupções e SQLite. |
| `app_web.py` | Formulários, botões, indicadores e comparação. |
| `.streamlit/config.toml` | Tema, endereço local e porta. |
| `tests/` | Verificações das regras, fluxo, integração e interface. |

### Perguntas que você deve conseguir responder

- **Onde o LangGraph é usado?** Na construção dos nós, transições e checkpoints,
  em `construir_grafo()` de `fluxo.py`.
- **Por que não apenas um `if`?** O `if` expressa a decisão, enquanto o runtime
  coordena a pausa e a retomada do estado em diferentes execuções.
- **Quem calcula os minutos?** Uma função Python determinística, não o modelo.
- **Quem escolhe aprovar?** O estudante; a execução aguarda sua resposta.
- **Por que revisar não repete a IA?** A volta do grafo aponta para o cálculo,
  e não para o nó de geração.
- **O que significa persistência aqui?** Recuperar o estado de um planejamento
  em outro processo, usando o mesmo código e arquivo SQLite.

## LangSmith — complemento opcional

Defina no `.env` e reinicie o servidor:

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=sua-chave
LANGSMITH_PROJECT=telp-plano-b
```

Execute uma sessão e consulte o projeto no painel do LangSmith para inspecionar as
chamadas e os nós. A configuração usa o tracing integrado ao ecossistema LangChain;
fica desativada por padrão. Habilitá-la envia registros ao serviço externo. O
LangSmith permite inspecionar o processo e não substitui o SQLite nem implementa
automaticamente avaliação de qualidade. Essa integração exige credenciais próprias.

## Testar

```bash
python -m pip install -r requirements-dev.txt
./testar.sh
```

Os testes são independentes de contas de IA. Verificam as duas distribuições em
todo o intervalo permitido, pausa e aprovação, isolamento dos planos, não repetição
da geração, tratamento de falha, recuperação em **outro processo Python** e os
formulários da interface com `Streamlit AppTest`. A integração Gemini é exercitada
com cliente simulado; testar uma chamada real exige a chave da sua conta.

`requirements.in` contém as dependências diretas. `requirements.txt` fixa também
as transitivas, e `requirements-dev.txt` acrescenta pytest e Ruff.

## Relação com a avaliação

- **Completude (30%):** criação, revisão, recálculo, retomada e aprovação.
- **Inovação (20%):** adaptação ao imprevisto com intervenção humana, continuidade
  e comparação visível. A interface, sozinha, não garante originalidade.
- **Desafio ao vivo (30%):** parâmetros livres, entradas inválidas, valores curtos
  e recuperação verificável. O enunciado não exige live coding.
- **Domínio técnico (20%):** funções pequenas, regras explícitas e responsabilidades
  separadas para permitir explicar e ajustar a implementação.

A modalidade 3 admite LangGraph e uma funcionalidade útil e interativa. A aceitação
das funcionalidades propostas fora da lista de exemplos deve ser validada pelo
professor, conforme o enunciado fornecido.

## Referências

- [Graph API do LangGraph](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [Interrupções e revisão humana](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [Persistência](https://docs.langchain.com/oss/python/langgraph/persistence)
- [Integração Gemini](https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai)
- [Disponibilidade dos modelos Gemini](https://aistudio.google.com/docs/deprecations#gemini-2.5-flash-models)
- [Formulários Streamlit](https://docs.streamlit.io/develop/concepts/architecture/forms)
- [Observabilidade LangSmith](https://docs.langchain.com/langsmith/observability)
