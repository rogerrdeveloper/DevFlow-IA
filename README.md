# DevFlow AI

Equipe de nove agentes para transformar um briefing em uma **proposta técnica de software**. O n8n executa as chamadas de cada papel no LM Studio, o Tech Lead faz a revisão técnica e o cliente aprova cada etapa pelo painel. A entrega final reúne requisitos, arquitetura, UX, lógica de negócio, interface, cenários de teste, planejamento, matriz de rastreabilidade e aprovações. O software descrito no relatório permanece na fase de planejamento, conforme o slide do projeto.

## Comece pelo Windows

### 1. Instale os pré-requisitos

Use **Node.js 24 LTS**, **Python 3.11 ou superior** e o **LM Studio**. Se já usa o nvm para Windows, pode instalar e selecionar o Node por ele. No **Prompt de Comando (CMD)**, instale a versão do n8n preparada para este workflow.

```bat
node -v
py -3 --version
npm install -g n8n@2.48.8
```

Se seu Python estiver disponível pelo comando `python`, use `python --version`. O Python mantém o painel, a fila e o banco local com a biblioteca padrão. O n8n 2.48.8 é a versão usada como referência para o workflow.

[Instalação do n8n pelo npm](https://docs.n8n.io/hosting/installation/npm/) · [Node.js](https://nodejs.org/en/download) · [Python para Windows](https://www.python.org/downloads/windows/)

### 2. Inicie o LM Studio e o DevFlow

Abra **LM Studio → Developer**, carregue seu **Qwen3-VL-4B-Instruct** e inicie o servidor na porta **1234**. Os serviços usam endereços locais e a opção **Serve on Local Network** pode ficar desligada. Uma janela de **16.384 tokens** é um ponto de partida se couber na memória da sua máquina.

Extraia o ZIP e abra **`INICIAR.cmd`**. O atalho inicia o n8n em uma janela própria e mantém o painel aberto na janela atual. Se o n8n já responder na porta 5678, ele é reutilizado. Mantenha as duas janelas abertas durante o uso.

Para iniciar manualmente, rode `n8n` em um CMD. Em outro CMD, dentro da pasta extraída, rode `py -3 app\server.py`. Use `python app\server.py` se essa for a forma de executar Python na sua máquina.

Se quiser verificar o modelo e a saída estruturada antes do briefing, execute no PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\verificar-lm.ps1
```

Se houver mais de um Qwen, o script lista os IDs. Use `-Modelo "ID_EXATO"` e preencha o mesmo ID em `LM_STUDIO_MODEL` no arquivo `.env`. O atalho cria o `.env` na primeira execução. Para criar manualmente, copie `.env.example` para `.env`. Se o LM Studio exigir autenticação, informe `LM_STUDIO_TOKEN` e use `-Token` no verificador. Reinicie o painel depois de editar o arquivo.

[Servidor local do LM Studio](https://lmstudio.ai/docs/developer/core/server) · [Saída estruturada](https://lmstudio.ai/docs/developer/openai-compat/structured-output)

### 3. Importe e publique o workflow

1. Abra [n8n em localhost:5678](http://localhost:5678) e crie sua conta local na primeira inicialização.
2. Crie um workflow vazio. No menu de três pontos, use **Import from File** e selecione `n8n/DevFlow_AI.json`.
3. Salve e clique em **Publish**. Se já importou o DevFlow anterior, despublique aquele workflow primeiro. O gatilho publicado procura trabalho na fila a cada dez segundos.
4. Abra o [painel do DevFlow em localhost:8787](http://localhost:8787). Escreva o briefing na conversa ou clique em **Usar exemplo da barbearia** e depois em **Enviar**.
5. Acompanhe o painel **Equipe de agentes** e abra os detalhes das propostas na conversa. Use **Aprovar etapa** ou escreva no campo de mensagem para solicitar ajustes e responder a perguntas.
6. Após nove aprovações, use **Ver relatório** para ler, imprimir ou salvar em PDF. O menu **Arquivos** também oferece o Markdown e o JSON de auditoria.

Se quiser começar pelo próprio chat do n8n, abra **Receber briefing pelo chat** no workflow e copie a URL de produção exibida no nó publicado. Envie o briefing. O chat fornece o link do projeto no painel, onde acontecem as aprovações. Use `/ajuda` ou `/status ID` para consultar os comandos.

[Chat Trigger](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-langchain.chattrigger/) · [Schedule Trigger](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.scheduletrigger/)

### Atualize e retome um projeto

1. Pare o DevFlow com `Ctrl+C` no terminal que executa `INICIAR.cmd`. Para manter o projeto local, copie a pasta `app` do ZIP novo para a pasta em que você já usa o DevFlow. Aceite a substituição dos arquivos de `app`. O `.env` e o banco `.devflow/devflow.sqlite` ficam fora dessa pasta.
2. Abra `INICIAR.cmd` e atualize o navegador. O mesmo workflow publicado já funciona se tiver a correção que lê `body` ou `data` na resposta do LM Studio.
3. Abra a conversa existente. Se o Engenheiro de Testes estiver aguardando esclarecimento ou pausado, **Refazer plano de testes** retoma a etapa com as decisões aprovadas. Se houver um parecer com ajustes na conversa, use **Autorizar retrabalho** para corrigir os pontos indicados.
4. Se uma etapa estiver pausada por erro de contrato, como RNF ausente ou `TEL-01`, clique em **Tentar novamente** na conversa existente. O DevFlow preserva os aceites. Se você quiser decidir com o material disponível, clique em **Usar proposta preliminar** e confira o conteúdo.

Para recuperar pela auditoria em outra instalação, abra **Importar auditoria** na barra lateral. Você pode selecionar o `.json` exportado ou colar o JSON completo. O importador preserva o briefing, os esclarecimentos, os pareceres, as aprovações e os eventos. Se o snapshot antigo estiver pedindo esclarecimentos após a etapa de requisitos, retoma a etapa pendente automaticamente. Propostas já aguardando aceite continuam aguardando decisão humana. Se o mesmo projeto já existir, a versão do banco atual é aberta.

O texto visível da conversa, sem o JSON exportado, não contém os artefatos estruturados necessários para restaurar o projeto.

### Demonstração com respostas fixas

Com o painel fechado, execute no CMD e escolha **Usar exemplo da barbearia** quando abrir o painel. O mesmo workflow publicado atende aos dois modos.

```bat
INICIAR.cmd -Demo
```

O exemplo da barbearia usa respostas fixas e permite percorrer a fila, aprovar etapas e emitir o relatório sem conectar ao LM Studio. Para usar seu Qwen, encerre o painel e execute `INICIAR.cmd` com `DEVFLOW_MODE=live` em `.env`. Cada projeto mantém o modo em que foi iniciado.

## Como os agentes cooperam

| Ordem | Agente | Entrega |
| --- | --- | --- |
| 1 | Tech Lead | Objetivos, escopo, dependências da equipe e critérios de saída |
| 2 | Analista de requisitos | Requisitos RF/RNF, premissas e critérios de aceite |
| 3 | Arquiteto de software | Módulos, dados, alternativas e decisões arquiteturais |
| 4 | Designer de interface | Jornadas, telas, acessibilidade e recuperação de erros |
| 5 | Desenvolvedor de lógica de negócio | Regras, estados, validações e contratos descritos em texto |
| 6 | Desenvolvedor de interface | Componentes, estados da interface e integrações |
| 7 | Engenheiro de testes | Estratégia, cenários e rastreabilidade de requisitos |
| 8 | Gerente de projeto | Fases, marcos, dependências, papéis e riscos |
| 9 | Redator técnico | Resumo executivo, decisões transversais e próximos passos |

A partir da etapa 2, o Tech Lead revisa as propostas. Quando o parecer pede mudanças, clique em **Autorizar retrabalho** para solicitar os ajustes ou em **Avançar com ressalva** para seguir por decisão própria. O retrabalho aplica alterações por ID e campo. Se as tentativas falharem, a última proposta válida volta para sua decisão. Ao avançar com ressalva, o parecer e a decisão do usuário continuam na auditoria. A observação adicional é opcional.

Na primeira tentativa, o teto de resposta é de 420 tokens para o parecer, 800 para o complemento, 850 para o retrabalho e 1.550 para a maior parte das propostas. O QA usa até 1.850. Se o LM Studio sinalizar truncamento, a fila amplia o orçamento da próxima tentativa até o limite definido por `LM_MAX_TOKENS`.

Cada papel tem campos próprios para os tipos obrigatórios. O DevFlow atribui números aos novos itens, corrige abreviações inequívocas como `TEL-01` para `TELA-01` e reaproveita rascunhos válidos quando faltam categorias. Se o Analista continuar sem RNF após pedir complemento, o sistema sugere um RNF com base em um RF existente. A proposta segue para revisão e aceite.

Após até três falhas em uma fase, o DevFlow apresenta a melhor proposta disponível para revisão humana. Quando a elaboração falha, ele monta um rascunho preliminar a partir do briefing, das decisões aprovadas e dos itens aproveitáveis. Se apenas o parecer falhar, o usuário pode pedir outro parecer ou avançar com ressalva. O fluxo espera a decisão do usuário antes de chamar o próximo papel.

O Tech Lead inicial e o Analista podem abrir uma rodada de esclarecimentos cada. Os demais agentes trabalham com as informações aprovadas e registram lacunas em premissas ou riscos. O Engenheiro de Testes usa critérios aprovados para definir estado inicial, ação e resultado observável. Quando faltam vínculos, o DevFlow acrescenta cenários preliminares sem substituir os casos válidos.

O serviço Python registra a fila, estados, artefatos e decisões em SQLite. No grafo n8n, um Switch seleciona qual dos nove nós de papel chama o LM Studio, e um nó comum registra o resultado. A execução usa um único modelo carregado, com nove personas e contratos diferentes. A inferência segue uma tarefa por vez entre os projetos, evitando disputa por memória no computador.

## Se algo travar

| Sintoma | Como diagnosticar e retomar |
| --- | --- |
| Projeto fica na fila | Confira se o workflow está publicado, se as janelas estão abertas e se `http://127.0.0.1:8788/health` retorna `status: ok`. O nó manual pode processar uma tarefa para diagnóstico. |
| Resposta 401 ou 403 | Configure o token em `.env`, reinicie o painel e use **Tentar novamente**. |
| Resposta 404 | Rode `Invoke-RestMethod http://localhost:1234/v1/models` no PowerShell. Ajuste `LM_STUDIO_MODEL` com o ID completo e confirme a URL. |
| O LM Studio responde, mas o n8n falha | Confirme se o workflow importado usa `127.0.0.1:8788` e veja o erro na janela do n8n. |
| Envelope de resposta inválido em um workflow importado antes da correção | Abra o nó **Registrar resultado e decidir próximo estado**. No campo **JSON**, troque `body: $json.body ?? null` por `body: $json.body ?? $json.data ?? null`. Publique a alteração e use **Tentar novamente** se o projeto estiver pausado. |
| Porta ocupada | Confira se o n8n já está aberto na 5678 e se já existe um painel do DevFlow na 8787/8788. |
| JSON inválido ou resposta truncada | Confira a janela no LM Studio, aumente `LM_MAX_TOKENS` com folga de contexto ou reduza o briefing. Use o script de verificação e solicite nova tentativa. |
| Inferência demora ou expira | Mantenha uma inferência por vez, aumente `LM_TIMEOUT_SECONDS` se necessário e confira memória e latência no LM Studio. |
| A interface e a proposta divergem | Peça ajuste com o ID afetado. Se a divergência nasceu em uma decisão aprovada, reabra a etapa responsável. |
| Reinício durante uma etapa | Após o vencimento da reserva da tarefa, a fila faz nova tentativa. As etapas aprovadas ficam em `.devflow/devflow.sqlite`. |

Para parar, use **Ctrl+C** na janela do painel e na do n8n. Abra novamente `INICIAR.cmd` para retomar. O banco do projeto fica em `.devflow/devflow.sqlite`, relativo à pasta extraída. Ao levar a instalação para outra pasta, copie `.devflow` com o painel encerrado se quiser levar os projetos e aprovações.

## Materiais do projeto

| Pasta ou arquivo | Conteúdo |
| --- | --- |
| `INICIAR.cmd` | Atalho de inicialização do Windows |
| `n8n/DevFlow_AI.json` | Workflow importável |
| `app/agents.py` | Prompts completos, personas, critérios de revisão e contratos |
| `docs/AGENTES.md` | Referências do GitHub, aplicação por papel e reflexão para a entrega |
| `docs/VALIDACAO.md` | Casos de uso, comportamento em falhas e roteiro de demonstração |
| `examples/` | Briefings de entrada |
| `tests/` | Testes do núcleo e simulação dos nós exportados |
| `evidencias/` | Relatório e auditoria da demonstração |
