# Casos de uso, falhas e verificação

## Cenários de uso

| Caso | Ação | Resultado esperado |
| --- | --- | --- |
| Planejamento de uma barbearia | Envie `examples/01-barbearia.txt`. Revise e aprove as nove contribuições. | Relatório com regras de agenda, referências, casos de teste e aprovações. O modo demonstração reproduz este cenário. |
| Briefing com decisões em aberto | Envie `examples/02-briefing-ambiguo.txt` em modo LM Studio. | Se a falta de informação impedir a etapa, o agente faz perguntas e a fila para até a resposta. Se for possível avançar, a opção aparece como premissa identificada. |
| Reserva de laboratórios | Envie `examples/03-reserva-de-laboratorio.txt` em modo LM Studio. | Propostas baseadas em papéis, autorização, concorrência e trilha de status desse briefing. |
| Revisão solicitada pelo cliente | Escreva a mudança no campo de mensagem da etapa e selecione **Enviar**. | O especialista recebe a proposta anterior e o feedback. A etapa volta ao cliente após a revisão técnica. |
| Auditoria antiga interrompida no QA | Importe o JSON completo pelo menu **Importar auditoria**. | As aprovações anteriores reaparecem e o QA retoma a etapa com os esclarecimentos já registrados. |
| Mudança em decisão aprovada | Informe o motivo e selecione a etapa em **Reabrir etapa aprovada**. | A sequência recomeça dali. O histórico preserva propostas e aprovações anteriores. |
| Saída pelo chat do n8n | Envie um briefing no Chat Trigger publicado. | O chat devolve um link para o projeto. É possível aprovar no painel e consultar o estado no chat. |
| Emissão final | Aprove a contribuição do Redator. | O relatório é emitido em HTML para leitura e impressão e fica disponível para exportação em Markdown. O JSON de auditoria registra as interações. |

## Falhas previstas

| Condição | Tratamento |
| --- | --- |
| Fila vazia ou aguardando aceite | O n8n encerra aquele disparo. Nenhuma inferência é iniciada. |
| Duas execuções concorrentes | A fila usa transação e reserva temporária. Apenas uma tarefa é entregue por vez. |
| Clique repetido ou duas abas | Ações com o mesmo ID são idempotentes. Uma versão desatualizada recebe um conflito e o painel atualiza os dados. |
| n8n para após reservar uma tarefa | A reserva vence após o timeout mais 120 segundos. O estado aprovado permanece e a fase volta para a fila com tentativa contabilizada. |
| Resposta tardia ou duplicada | A reserva não pode mais alterar o estado. No cancelamento, a fila aguarda o término ou vencimento da chamada em curso. |
| Timeout, desconexão, 429 ou 503 | São feitas até três tentativas por fase com espera crescente. Se persistir, a proposta disponível segue para revisão humana. |
| Endpoint, credencial ou modelo inválido | O painel pausa a fase com diagnóstico. A pessoa pode retomar após corrigir o ambiente ou abrir uma proposta preliminar para revisão. |
| Qwen indisponível para descoberta | A seleção automática exige um único Qwen de geração retornado por `/v1/models`. Caso contrário o painel pede o ID explícito. |
| JSON incompleto, propriedades duplicadas, IDs inválidos ou contrato incompatível | A chamada é contabilizada como falha. O modelo recebe o motivo na tentativa seguinte. A entrega inválida fica fora das aprovações. |
| Agente retorna código ou tenta adiantar a sequência | O prompt exige linguagem natural e a validação rejeita padrões comuns de código. As transições e aprovações só ocorrem por regra do sistema. |
| Proposta com tipo obrigatório ausente | Os itens válidos são mantidos e o próximo pedido solicita só as categorias ausentes. O complemento pode usar até dois lugares adicionais, preservando o rascunho de até seis itens. |
| Analista retorna RF sem RNF e o complemento falha no contrato | Um RNF preliminar é proposto com base em um RF. O histórico indica a origem e a entrega passa pelo Tech Lead e pelo aceite humano. |
| QA sem referência a um RF/RNF | O DevFlow complementa a matriz com cenários preliminares derivados dos critérios aprovados. Se o QA falhar três vezes no contrato, monta a matriz inteira e envia para revisão. |
| Parecer técnico inválido | O Tech Lead recebe o erro e tenta emitir um parecer válido. Após três falhas, a proposta fica disponível para nova tentativa de parecer ou decisão humana com ressalva registrada. |
| Projeto antigo parado no QA | A ação **Refazer plano de testes** coloca a etapa na fila com o parecer disponível e preserva as aprovações anteriores. |
| Tech Lead aponta um bloqueio | A fila aguarda o cliente. **Autorizar retrabalho** solicita os ajustes. **Avançar com ressalva** registra o parecer e a decisão do cliente, com observação opcional. |
| Retrabalho devolve alterações inválidas repetidamente | Após o limite de tentativas, o DevFlow restaura a última proposta válida e o parecer associado, quando disponível. |
| ID irregular ou abreviado | O DevFlow normaliza formas inequívocas como `TEL-01` para `TELA-01`, mantém os IDs válidos e evita alterações nos outros campos. |
| Repetição de esclarecimentos ou de revisões | Uma rodada de perguntas por etapa inicial. Depois, a etapa precisa produzir uma proposta. Há até seis revisões manuais por etapa, cinco reaberturas e 180 inferências por projeto. |
| Relatório solicitado antes do aceite final | O endpoint retorna conflito. É possível consultar a auditoria e as contribuições já aprovadas no painel. |

## O que foi executado neste pacote

- **49 testes automatizados** do núcleo Python passaram. Os nove agentes foram testados com correção de um campo e com três respostas inválidas em cada etapa até o relatório. A suíte também cobre o projeto pausado por `TEL-01`, a retomada após falha de retrabalho, o parecer preservado e a cobertura de testes sem descartar casos válidos.
- **Simulação HTTP do workflow exportado** passou com **17 chamadas e 9 aprovações** no ciclo normal. No ciclo com falhas, a fila retomou uma auditoria pausada por RNF ausente, normalizou `TEL-01`, aplicou só o ajuste solicitado no Designer e registrou o avanço com ressalva antes de emitir o relatório.
- **Modo live com servidor de modelo simulado** passou com descoberta do modelo, respostas validadas contra os schemas enviados, RNF em branco na elaboração, complemento e relatório final. O servidor simulado verificou a integração HTTP.
- **Lógica do painel** verificada com um DOM simulado. Foram checados os estados de fila, execução e revisão, o cronômetro, a anexação de mensagens ao histórico existente e o foco nos painéis compactos.
- **Regressão do envelope de resposta** coberta na simulação HTTP. O nó HTTP Request em modo texto entrega o conteúdo no campo `data` por padrão. A expressão anterior perde esse conteúdo e reproduz o erro de envelope. A expressão corrigida encaminha o conteúdo e permite concluir o projeto.
- A renderização final em um navegador, o runtime nativo do n8n, o acionador do Windows e a inferência com o Qwen4B instalado ainda precisam ser validados no computador de destino.

## Referências da interface

- A hierarquia tipográfica usa Rubik nos títulos e Open Sans nas mensagens e nos controles. As fontes são servidas pelo painel local. [Rubik](https://github.com/googlefonts/rubik) · [Open Sans](https://github.com/googlefonts/opensans)
- A interface reúne ações contextuais, informações progressivas e feedback de execução. O carregamento respeita a preferência por movimento reduzido. [Frontend Design, Anthropic](https://github.com/anthropics/skills/blob/main/skills/frontend-design/SKILL.md) · [Web Interface Guidelines, Vercel](https://github.com/vercel-labs/web-interface-guidelines/blob/main/AGENTS.md)

## Como repetir

Para testar a lógica de aprovação com Python 3.11 ou posterior, execute na raiz do projeto.

```text
python -m unittest discover -s tests -v
node tests/testar_painel.mjs
```

Para testar o **n8n instalado**, suba em modo demonstração, importe e publique o workflow e abra outro Prompt de Comando na pasta extraída e execute o comando abaixo. O roteiro cria um projeto de teste, acompanha as nove etapas, aprova as respostas fixas e confere a entrega. Reserve cerca de três minutos para o agendamento.

```bat
py -3 scripts\testar_demo_n8n.py
```

Para testar o **seu Qwen**, volte ao modo live, rode `scripts/verificar-lm.ps1` e envie um projeto novo com o briefing da barbearia. Verifique se o Analista distingue regras e premissas, se o parecer bloqueia contradições materiais e se os cenários QA cobrem todos os requisitos. Registre tempos e correções para comparar quantizações ou modelos.

O simulador `tests/simular_workflow.mjs` usa Node.js 20+ e um servidor Python local em modo `demo`, com portas 8787 e 8788 acessíveis no mesmo ambiente. Ele verifica o grafo e as expressões sem importar o workflow no runtime n8n.

## Roteiro para apresentação

1. Abra o workflow publicado no n8n e mostre os nove nós, a fila e a entrada pelo chat.
2. Carregue um briefing pelo painel. Mostre o plano inicial, peça uma correção com motivo e aprove a nova versão.
3. Abra a auditoria de um projeto já completo. Identifique uma proposta, o parecer do Tech Lead e a decisão do cliente.
4. Abra o relatório da barbearia. Mostre como o requisito de exclusividade da vaga aparece ligado à decisão de persistência e ao cenário de concorrência.
5. Explique o próximo teste que a equipe faria com o modelo local e os critérios para comparar o resultado.
