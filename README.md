<img src="DevFlowAI/app/logo.png" alt="Logotipo do DevFlow AI" width="88">

# DevFlow AI

O DevFlow AI transforma um briefing em um **plano técnico de software** com nove agentes de IA. A equipe detalha requisitos, arquitetura, interface, regras de negócio, testes e marcos de entrega. Ao final, o painel reúne as contribuições aprovadas em um relatório técnico para orientar a implementação.

O fluxo roda localmente no Windows, sem Docker. O **n8n** orquestra as tarefas, o **LM Studio** executa o **Qwen3-VL-4B-Instruct** e você acompanha as propostas, os pareceres e as decisões em um painel de conversa.

[Instalação](#instalação-no-windows) · [Como usar](#como-usar) · [Equipe de agentes](#equipe-de-agentes) · [Guia em PDF](docs/DevFlow_AI_Guia_Windows.pdf) · [Relatório de exemplo](evidencias/Relatorio_Demo_Barbearia.md)

## Como funciona

O Tech Lead propõe o plano inicial. Cada especialista recebe as decisões já aprovadas. A partir da segunda etapa, o Tech Lead revisa a proposta antes de apresentá-la para sua decisão.

```mermaid
flowchart TD
    A[Enviar briefing] --> B[Elaborar proposta da etapa]
    B --> C[Revisar proposta a partir da segunda etapa]
    C --> D{Decisão do usuário}
    D -->|Autorizar ajustes| E[Alterar apenas os pontos solicitados]
    E --> C
    D -->|Aprovar etapa| F{Última etapa?}
    F -->|Não| B
    F -->|Sim| G[Gerar relatório técnico]
```

- **Retrabalho pontual** · O especialista recebe os ajustes solicitados e o DevFlow reaproveita os demais campos da proposta.
- **Rastreabilidade** · O plano de testes relaciona cada requisito aprovado a cenários planejados.
- **Histórico local** · Propostas, aprovações e eventos ficam em SQLite. A auditoria em JSON permite retomar um projeto em outra instalação.

## Instalação no Windows

### 1. Prepare o ambiente

Na página do GitHub, clique em **Code → Download ZIP** e extraia o projeto. Abra a pasta que contém `INICIAR.cmd`. Instale **Python 3.11 ou superior** e use **Node.js 24 LTS**.

Para usar o Node portátil, baixe o ZIP do [Node.js 24.22.3 para Windows x64](https://nodejs.org/en/download/archive/v24.22.3) e extraia em `%USERPROFILE%\DevFlowTools`. No **Prompt de Comando (CMD)**, ajuste `NODE24` para a pasta que contém `node.exe`.

```bat
set "NODE24=%USERPROFILE%\DevFlowTools\node-v24.22.3-win-x64"
set "PATH=%NODE24%;%APPDATA%\npm;%PATH%"
where node
node -v
npm -v
py -3 --version
```

Confirme que `node -v` começa com `v24.`. Se usar o Node portátil, repita os comandos `set` ao abrir um novo CMD. Se o Python estiver disponível pelo comando `python`, confira com `python --version`.

[Baixar Python para Windows](https://www.python.org/downloads/windows/)

### 2. Instale o n8n

No mesmo CMD, instale a versão de referência do projeto.

```bat
npm install -g n8n@2.48.8
n8n --version
```

### 3. Configure o LM Studio

1. Instale o [LM Studio](https://lmstudio.ai/download). Na aba **Discover**, procure **Qwen3-VL-4B-Instruct GGUF**. A opção **Q4_K_M** é um ponto de partida.
2. Na aba **Developer**, carregue o modelo e inicie o servidor local na porta **1234**.
3. No CMD, consulte os modelos e copie o valor exato do campo `id` do Qwen.

```bat
curl.exe -fsS http://127.0.0.1:1234/v1/models
```

Na pasta do DevFlow, crie o arquivo de configuração se ele ainda não existir.

```bat
if not exist .env copy .env.example .env
notepad .env
```

Confira as linhas abaixo e substitua o exemplo de `LM_STUDIO_MODEL` pelo ID retornado pela API. Se o servidor local exigir autenticação, use o token na consulta à API e preencha `LM_STUDIO_TOKEN` no `.env`.

```dotenv
DEVFLOW_MODE=live
LM_STUDIO_URL=http://127.0.0.1:1234
LM_STUDIO_MODEL=qwen3-vl-4b-instruct
```

### 4. Inicie e publique o workflow

Execute na raiz do projeto.

```bat
INICIAR.cmd
```

O atalho inicia o painel e abre o n8n se ele estiver parado. Para iniciar manualmente, use `n8n start` no CMD com o Node 24 selecionado. Em outro CMD, na pasta do projeto, rode `INICIAR.cmd -SomentePainel`.

1. Abra o [editor do n8n](http://localhost:5678) e crie a conta local no primeiro acesso.
2. Em um workflow vazio, abra o menu de três pontos, escolha **Import from File** e selecione [`n8n/DevFlow_AI.json`](n8n/DevFlow_AI.json).
3. Salve e clique em **Publish**. Mantenha o n8n e o LM Studio abertos e acesse o [painel do DevFlow](http://localhost:8787).

## Como usar

1. Em **Nova conversa**, informe objetivo, público, funcionalidades e regras. Para experimentar, clique em **Usar exemplo da barbearia** e depois em **Enviar**.
2. Abra a proposta de cada agente. Responda aos esclarecimentos quando aparecerem e clique em **Aprovar etapa** quando estiver de acordo.
3. Se o Tech Lead sinalizar um problema, clique em **Autorizar retrabalho**. Você pode acrescentar uma orientação no campo de mensagem. Revise a versão atualizada antes de aprová-la.
4. Após as nove aprovações, clique em **Ver relatório** e use **Imprimir / salvar PDF**. Pelo menu **Arquivos**, também é possível baixar o Markdown e exportar a auditoria em JSON.

**Modo demonstração.** Com o painel encerrado, execute `INICIAR.cmd -Demo` e escolha **Usar exemplo da barbearia**. Esse modo usa respostas fixas e permite testar o workflow publicado sem carregar o Qwen.

## Equipe de agentes

| Ordem | Agente | Entrega |
| --- | --- | --- |
| 1 | Tech Lead | Escopo, plano inicial e critérios para aprovação |
| 2 | Analista de requisitos | Requisitos funcionais e não funcionais, premissas e critérios de aceite |
| 3 | Arquiteto de software | Módulos, dados e decisões de arquitetura |
| 4 | Designer de interface | Jornadas, telas, acessibilidade e estados de erro |
| 5 | Desenvolvedor de lógica de negócio | Regras, validações, estados e contratos |
| 6 | Desenvolvedor de interface | Componentes, interações e integrações |
| 7 | Engenheiro de testes | Estratégia, cenários Dado/Quando/Então e cobertura de requisitos |
| 8 | Gerente de projeto | Fases, marcos, dependências, responsabilidades e riscos |
| 9 | Redator técnico | Síntese executiva, decisões e próximos passos |

## Estrutura do projeto

| Caminho | Conteúdo |
| --- | --- |
| [`app/`](app/) | Painel em HTML, CSS e JavaScript, serviço Python, agentes e geração de relatório |
| [`n8n/DevFlow_AI.json`](n8n/DevFlow_AI.json) | Workflow de orquestração importável |
| [`docs/`](docs/) | Guia de uso, referências dos agentes e roteiro de validação |
| [`examples/`](examples/) | Briefings para experimentar o fluxo |
| [`evidencias/`](evidencias/) | Relatório e auditoria da demonstração |
| [`tests/`](tests/) | Testes do serviço, do painel e das expressões do workflow |

## Se o fluxo parar

| Sintoma | O que verificar |
| --- | --- |
| `n8n` não é reconhecido | Confirme `node -v`, rode `npm prefix -g` e verifique se o diretório retornado está no `PATH`. |
| Projeto fica **Na fila** | Confirme que o workflow está publicado e que o n8n e o painel do DevFlow estão abertos. |
| Modelo ausente ou erro de conexão | Confira a porta 1234, o modelo carregado e o ID retornado por `/v1/models`. Após editar o `.env`, reinicie o painel e use **Tentar novamente**. |

O banco local fica em `.devflow/devflow.sqlite`. Para recuperar um projeto em outra instalação, abra **Importar auditoria** no painel e selecione o JSON completo exportado. Use o mesmo modo de execução do projeto original. Mantenha o `.env`, o banco local e as auditorias reais fora do Git.

Mais detalhes no [guia em PDF](docs/DevFlow_AI_Guia_Windows.pdf), na [documentação dos agentes](docs/AGENTES.md) e no [roteiro de validação](docs/VALIDACAO.md).
