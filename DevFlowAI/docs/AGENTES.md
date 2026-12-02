# Personas, prompts e referências

O projeto usa os nove papéis enumerados no slide “Projeto DevFlow AI”, com orquestração hierárquica, execução sequencial e intervenção humana. O Tech Lead produz o plano inicial e revisa o conteúdo técnico. O n8n conduz a execução de cada papel a partir da fila. O serviço de estado confere contratos, sequência, limites de repetição, idempotência e autorizações de avanço.

Os prompts efetivamente enviados estão em `app/agents.py`: instrução comum, persona por papel, prompt independente de revisão e composição de contexto. As técnicas abaixo foram adaptadas em português aos papéis. Os repositórios servem de referência para os prompts e não são instalados como extensões. Cada chamada recebe o briefing, as decisões recentes do cliente, o catálogo de IDs e os recortes das entregas aprovadas pertinentes ao papel.

| Papel e personalidade | Prática aplicada | Risco de um prompt mal configurado | Referências |
| --- | --- | --- | --- |
| Tech Lead · direto e colaborativo | Planeja dependências, estabelece critérios de saída e solicita ajustes localizados quando há conflito ou requisito omitido. | Aprovar contradições ou insistir em mudanças sem critério verificável. | [GitHub Spec Kit](https://github.com/github/spec-kit), [Architecture Decision Record](https://github.com/architecture-decision-record/architecture-decision-record) |
| Analista · investigativo e preciso | Usa Specify/Clarify para explicitar atores, requisitos testáveis e ambiguidades. Distingue premissas de decisões do cliente. | Converter suposições em regras obrigatórias ou esquecer requisitos não funcionais. | [Spec Kit Specify](https://github.com/github/spec-kit/blob/main/templates/commands/specify.md), [Cucumber Docs](https://github.com/cucumber/docs) |
| Arquiteto · pragmático e analítico | Usa arc42 para delimitar módulos e integrações e ADR para documentar alternativas, consequências e trade-offs. | Induzir arquitetura excessiva ou omitir comportamento em falhas. | [arc42](https://github.com/arc42/arc42-template), [Architecture Decision Record](https://github.com/architecture-decision-record/architecture-decision-record) |
| Designer · empático e inclusivo | Planeja a jornada principal, feedback, recuperação, teclado, foco e estados de tela. | Criar apenas o caminho feliz ou propor interações inacessíveis. | [GOV.UK Frontend](https://github.com/alphagov/govuk-frontend), [WAI-ARIA APG](https://github.com/w3c/aria-practices) |
| Desenvolvedor de lógica · rigoroso | Descreve estados, invariantes, concorrência, permissões, idempotência e contratos. Aplica estrutura conceitual do OpenAPI em linguagem natural. | Permitir perda de estado, duplicidade ou contrato incompleto. | [dotnet/eShop](https://github.com/dotnet/eShop), [OpenAPI Specification](https://github.com/OAI/OpenAPI-Specification) |
| Desenvolvedor de interface · organizado | Descreve componentes, entradas, eventos e variantes isoláveis, incluindo estados vazio, erro e carregamento. | Entregar um mapa de telas que não consegue lidar com resultados reais do servidor. | [Storybook](https://github.com/storybookjs/storybook), [WAI-ARIA APG](https://github.com/w3c/aria-practices) |
| Engenheiro de testes · cético | Aplica Dado/Quando/Então, testes observáveis e isolamento. Vincula cada RF/RNF aprovado a um cenário com ID. | Dar falsa sensação de cobertura ou alegar testes executados no produto futuro. | [Cucumber Docs](https://github.com/cucumber/docs), [Playwright Best Practices](https://github.com/microsoft/playwright/blob/main/docs/src/best-practices-js.md) |
| Gerente de projeto · realista | Divide a entrega por marcos, tarefas, dependências e responsável. Registra risco e mitigação com critérios de saída. | Apresentar uma data estimada como compromisso ou ignorar dependências. | [GitHub Docs](https://github.com/github/docs), [Marcos no GitHub](https://docs.github.com/en/issues/using-labels-and-milestones-to-track-work/creating-and-editing-milestones-for-issues-and-pull-requests) |
| Redator · formal e claro | Organiza resumo executivo e próximos passos, preserva os termos aprovados e distingue projeto de evidência de execução. | Alterar escopo no fechamento ou inventar dados para preencher o relatório. | [GitHub Docs Style Guide](https://docs.github.com/en/contributing/style-guide-and-content-model/style-guide) |

## Roteiro textual das interações

1. O cliente descreve ideia, público, regras e limites.
2. O Tech Lead estrutura etapas e critérios. O cliente aprova o plano.
3. O Analista extrai requisitos. A LLM pode pedir esclarecimentos precisos, e a execução fica aguardando.
4. Após a revisão técnica e a aprovação dos requisitos, o Arquiteto propõe decisões e explicita concessões.
5. O Designer define a jornada. Os dois desenvolvedores planejam as regras e os contratos necessários a essa experiência.
6. O Engenheiro de testes recebe os critérios aprovados completos e aplica o roteiro em `app/qa.py`. Cada caso novo define Dado, Quando e Então e cita os requisitos que demonstra. O Tech Lead verifica contradições, lacunas de cobertura e evidências observáveis. Um pedido de ajustes indica o ID do caso ou requisito e o ponto a corrigir. Em uma revisão, o agente recebe os itens anteriores e o feedback registrado.
7. O Gerente sequencia os marcos e registra riscos. O Redator sintetiza o conjunto.
8. A última aprovação libera a montagem das seções completas, a matriz e o registro de aprovações.

## Reflexão para a apresentação

- Na barbearia, requisitos e QA tornam a disputa de um horário mensurável. O arquiteto incorpora a exclusividade ao plano de persistência. UX e interface dão ao cliente uma ação de recuperação quando perde a vaga.
- Um conflito possível é a interface prometer confirmação imediata enquanto a reserva ainda está em disputa. O Tech Lead pode devolver a proposta com o ID afetado e pedir que o estado de processamento, o conflito e a confirmação sejam explicitados. Se o conflito nascer na regra de negócio já aprovada, o cliente pode reabrir essa etapa.
- A memória persistente e os limites da fila substituem o loop aberto entre agentes da aula. Tipos de artefato, IDs e cobertura são verificados por código, enquanto coerência, priorização e clareza recebem revisão técnica e humana.
- Para evoluir a avaliação, compare o mesmo briefing com dois modelos e registre tempo por fase, taxa de JSON válido, pedidos de retrabalho e sua nota para a utilidade das entregas. O volume de contexto enviado, o modelo e o tamanho das respostas podem mudar esse resultado.

## Fontes da disciplina

- “3. Projeto DevFlow AI”, slides de objetivo, contexto, agentes e entrega esperada.
- “Padrões de Projeto para Agentes de IA”, slides de orquestração, hierarquia, sequência e Human-in-the-Loop.
- “Resumo da aula de hoje 10-11-2026”, notas sobre memória, passagem de contexto, loops, tokens e integração n8n com LM Studio.
