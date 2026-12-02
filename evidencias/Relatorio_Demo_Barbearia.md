# Agenda da barbearia

Proposta técnica · DevFlow AI

Projeto `eb27266cbaa74745b377183ab65a5c06` · Emitido em 2026-11-30T13:05:39+00:00

Execução com respostas de demonstração predefinidas. Os testes descritos são especificações de aceite para a futura implementação.

## Resumo executivo

A proposta organiza reservas, remarcações, cancelamentos e bloqueios das agendas da barbearia. Um armazenamento transacional reduz a duplicidade de reservas e preserva a marcação existente quando a remarcação falha. A interface prioriza uso no celular e por teclado, com alternativas quando a vaga é disputada. A implementação começa pela exclusividade da agenda, seguida das jornadas e da homologação.

## Briefing do cliente

Crie uma proposta para um sistema de agendamento de uma barbearia de Recife. Clientes devem consultar horários, reservar, remarcar e cancelar online. Cada barbeiro tem uma agenda e o gerente bloqueia períodos indisponíveis. Uma vaga não pode ser reservada duas vezes, mesmo se dois clientes confirmarem juntos. O sistema deve informar o resultado da reserva e oferecer horários alternativos quando a vaga for ocupada. O cliente pode cancelar até duas horas antes. O gerente pode cancelar em exceção e deve registrar o motivo. A experiência deve funcionar no celular e ser navegável por teclado. A primeira versão não inclui pagamentos nem integração com WhatsApp.

## 1. Estratégia técnica e critérios de saída

**Estratégia técnica e critérios de saída**

Planejar um MVP de agendamento com garantia de exclusividade por agenda, operação pela gerência e experiência acessível em celular.

### PLANO-01 · Escopo de entrega

Especificar atendimento, agendas e bloqueios. Reservar pagamentos e mensageria para nova discussão. Usar exclusividade do horário como foco de arquitetura e testes.

**Aceite** · A equipe valida jornadas, entregas e riscos antes da implementação.

### CRITERIO-01 · Condições de saída

Consolidar decisão de concorrência, acesso por papel, aceite de acessibilidade e matriz de requisitos com cenários.

**Aceite** · Cada requisito tem caso de teste planejado e o cliente aprova as decisões.

## 2. Requisitos funcionais e não funcionais

**Requisitos funcionais e não funcionais**

O cliente escolhe e mantém horários. A gerência controla indisponibilidades e exceções. A agenda mantém um resultado consistente sob disputa.

### RF-01 · Consultar e reservar

Clientes consultam vagas, reservam um horário e recebem confirmação ou alternativas se a vaga mudou.

**Aceite** · Dada uma vaga livre, quando reservada com sucesso, então a agenda registra uma confirmação e a tela exibe seu estado.

**Vínculos** · PLANO-01

### RF-02 · Remarcar, cancelar e bloquear

Clientes podem remarcar ou cancelar até duas horas antes. A gerência bloqueia períodos e pode cancelar em exceções com motivo registrado.

**Aceite** · Dado um cancelamento dentro da janela proibida, a ação do cliente é recusada e a exceção da gerência exige motivo.

**Vínculos** · PLANO-01

### RNF-01 · Exclusividade da vaga

Reservas concorrentes para o mesmo barbeiro e intervalo devem produzir no máximo uma confirmação.

**Aceite** · Dadas duas confirmações concorrentes para a mesma vaga, exatamente uma vence se não houver outro conflito, e a outra recebe alternativas.

**Vínculos** · CRITERIO-01

### RNF-02 · Acesso por celular e teclado

O fluxo deve funcionar em telas estreitas e permitir selecionar horários, preencher dados e confirmar por teclado.

**Aceite** · Concluir uma reserva com teclado em largura de 360 px, com foco identificável e mensagens associadas ao campo.

**Vínculos** · CRITERIO-01

## 3. Arquitetura, dados e decisões

**Arquitetura, dados e decisões**

Uma aplicação modular e um banco transacional mantêm agenda, reservas e autorizações consistentes.

### ADR-01 · Persistência com garantia de exclusividade

Alternativas avaliadas: checagem somente na tela e gravação serializada por agenda. Adotar garantia no armazenamento e transação para alterações. A transação aumenta a coordenação no banco e elimina confirmação duplicada.

**Aceite** · Uma corrida de gravação termina com apenas uma reserva ativa para a vaga.

**Vínculos** · RF-01, RNF-01

### MODULO-01 · Agenda, reservas e gerência

Separar catálogo de vagas, operações da reserva e administração. Persistir a trilha de mudanças com autor, horário e motivo quando obrigatório.

**Aceite** · Cada fronteira tem responsabilidade e estados definidos, e a auditoria registra a exceção de gerência.

**Vínculos** · RF-02

## 4. Experiência do usuário e acessibilidade

**Experiência do usuário e acessibilidade**

A jornada conduz da escolha do barbeiro e horário até a confirmação. Caso haja disputa, a pessoa volta à seleção com alternativas e mantém os dados preenchidos.

### JORNADA-01 · Reserva e recuperação

Selecionar barbeiro e dia, escolher horário, revisar dados e confirmar. Se a vaga for ocupada, exibir mensagem junto às alternativas e devolver o foco ao título do grupo de horários.

**Aceite** · A reserva é compreensível em celular e o fluxo de recuperação funciona por teclado.

**Vínculos** · RF-01, RNF-02

### TELA-01 · Agenda da gerência

Exibir períodos e estados por barbeiro. Pedir confirmação ao bloquear e motivo ao cancelar como exceção.

**Aceite** · A gerência identifica sobreposições de períodos e confirma ações com contexto.

**Vínculos** · RF-02

## 5. Regras de negócio e contratos

**Regras de negócio e contratos**

As regras da agenda são checadas no servidor, incluindo gravações simultâneas e autorização por operação.

### REGRA-01 · Reserva e remarcação atômicas

Confirmar no servidor a disponibilidade para o barbeiro. Remarcar preserva o horário anterior se a nova vaga falhar. Repetir a mesma solicitação não deve criar outra reserva.

**Aceite** · A agenda guarda apenas a reserva vencedora, e a remarcação recusada preserva a reserva anterior.

**Vínculos** · RF-01, RNF-01, ADR-01

### REGRA-02 · Cancelamento com auditoria

Calcular o limite pelo horário da reserva no fuso da operação. Aceitar ao menos duas horas de antecedência na regra proposta. Gerente exige justificativa. Bloqueio conflitante vai para confirmação operacional sem cancelamento implícito.

**Aceite** · Testar exatamente duas horas de antecedência, um segundo antes do limite e a exceção com e sem motivo.

**Vínculos** · RF-02

### CONTRATO-01 · Contrato de disponibilidade e reserva

A consulta recebe barbeiro e dia. A reserva recebe vaga, cliente e identificador da solicitação. Retornar confirmação, recusa de autorização, dado inválido ou conflito com alternativas.

**Aceite** · O consumidor consegue reagir ao erro sem perder dados; conflito se distingue de falha de conexão.

**Vínculos** · RF-01, RNF-01

**Premissas**

- Operação no fuso de Recife.

## 6. Interfaces, componentes e estados

**Interfaces, componentes e estados**

Interfaces reutilizáveis apresentam a agenda e preservam o estado do usuário quando a disponibilidade muda.

### COMP-01 · Seletor de agenda acessível

Usar controles nativos de data e grupo de horários navegável por teclado. Tratar vazio, carregamento, erro de consulta, seleção e atualização de vagas.

**Aceite** · Foco visível, mensagens anunciadas e fluxo legível na largura mínima definida.

**Vínculos** · RF-01, RNF-02, JORNADA-01

### INTEG-01 · Formulários e resultado

Enviar a confirmação com identificador estável. Desativar confirmação enquanto em andamento, preservar dados no erro e atualizar opções em caso de conflito. Exibir justificativa de gerência quando exigida.

**Aceite** · Verificar confirmação, colisão, erro recuperável e cancelamento excepcional no navegador.

**Vínculos** · RF-02, RNF-01, CONTRATO-01

## 7. Estratégia de testes e cenários de aceite

**Estratégia de testes e cenários de aceite**

A estratégia combina testes de regra, integração transacional e jornadas no navegador, com massa de dados isolada.

### TESTE-01 · Reserva concorrente e recuperação

Dado dois clientes e uma vaga livre
Quando ambos confirmarem a mesma vaga simultaneamente

**Aceite** · Então uma resposta confirma a reserva, a outra oferece horários alternativos e a agenda tem um só registro ativo para a vaga.

**Vínculos** · RF-01, RNF-01, REGRA-01

### TESTE-02 · Cancelamento no limite de antecedência

Dado duas reservas distintas, a duas horas e a uma hora da sessão
Quando o cliente tentar cancelar cada reserva

**Aceite** · Então a agenda registra o cancelamento da primeira e a segunda continua ativa com recusa visível ao cliente.

**Vínculos** · RF-02, REGRA-02

### TESTE-03 · Reserva móvel com teclado e erro de rede

Dado um navegador com 360 px de largura e uma vaga livre
Quando o cliente preencher e confirmar por teclado, receber um erro de conexão e tentar de novo

**Aceite** · Então o foco permanece visível, a mensagem está associada ao campo quando aplicável, os dados são preservados e só uma confirmação fica registrada.

**Vínculos** · RF-01, RNF-02, COMP-01

### TESTE-04 · Exceção de cancelamento pela gerência

Dado uma gerente autenticada e uma reserva a uma hora da sessão
Quando ela tentar cancelar sem motivo e repetir indicando o motivo

**Aceite** · Então a primeira tentativa é recusada e a segunda cancela a reserva, com autoria e motivo no registro de auditoria.

**Vínculos** · RF-02, REGRA-02, MODULO-01

### TESTE-05 · Remarcação para uma vaga ocupada

Dado um cliente com reserva remarcável e um horário que acaba de ser ocupado
Quando o cliente tentar remarcar para esse horário

**Aceite** · Então o sistema recusa a remarcação e a agenda mantém o horário original do cliente.

**Vínculos** · RF-02, REGRA-01

### TESTE-06 · Bloqueio de períodos por papel

Dado um período livre e duas contas de teste, cliente e gerência
Quando ambas tentarem bloquear o período, primeiro como cliente e depois como gerência

**Aceite** · Então a tentativa do cliente é recusada e o período bloqueado pela gerência sai da lista de vagas.

**Vínculos** · RF-02, JORNADA-01

## 8. Plano de entrega, dependências e riscos

**Plano de entrega, dependências e riscos**

Dividir a entrega em base da agenda, jornada de reserva, gerência e homologação. Nomear aprovadores por papel e reavaliar estimativas após validar capacidade.

### MARCO-01 · Prova de funcionamento da agenda

Arquitetura e lógica entregam a regra de concorrência antes da integração da confirmação. QA prepara testes determinísticos simultaneamente.

**Aceite** · Encerrar após validar disputa de vaga, remarcação e acesso por papel.

**Vínculos** · RNF-01, TESTE-01

### MARCO-02 · Homologação com usuários

UX e interface integram recuperação de conflito e operação da gerência. QA valida cenários e a gerência homologa o fluxo em celular.

**Aceite** · Demonstração de reserva por teclado e registro de exceção com motivo.

**Vínculos** · RF-02, RNF-02, TESTE-03

### RISCO-01 · Política de exceções indefinida

Definir quem pode liberar períodos bloqueados e acompanhar cancelamentos de exceção. Levantar capacidade e disponibilidade antes de prometer data.

**Aceite** · Responsável de negócio confirma política e registra decisões no início do trabalho.

**Vínculos** · RF-02

**Riscos e pendências**

- Validar equipe disponível antes de estimar datas.

## 9. Síntese, decisões transversais e próximos passos

**Síntese, decisões transversais e próximos passos**

### SINTESE-01 · Próximas decisões

Confirmar a política de liberação de horários e a capacidade da equipe. Validar a regra de concorrência antes de expandir o escopo.

**Aceite** · Negócio revisa a política de exceções e QA valida a matriz de cenários para futura execução.

**Vínculos** · MARCO-01, RISCO-01

## Matriz de rastreabilidade

| ID | Requisito | Artefatos de projeto | Testes previstos |
| --- | --- | --- | --- |
| RF-01 | Consultar e reservar | ADR-01, JORNADA-01, REGRA-01, CONTRATO-01, COMP-01, INTEG-01 | TESTE-01, TESTE-03 |
| RF-02 | Remarcar, cancelar e bloquear | MODULO-01, TELA-01, REGRA-02, INTEG-01 | TESTE-02, TESTE-04, TESTE-05, TESTE-06 |
| RNF-01 | Exclusividade da vaga | ADR-01, REGRA-01, CONTRATO-01, INTEG-01 | TESTE-01 |
| RNF-02 | Acesso por celular e teclado | JORNADA-01, COMP-01 | TESTE-03 |

## Aprovações

| Responsável pela entrega | Aceite do cliente (UTC) | Parecer técnico | Observação |
| --- | --- | --- | --- |
| Tech Lead | 2026-11-30T13:05:39+00:00 | Plano inicial do Tech Lead, sujeito à aprovação do cliente. | Aceite registrado na simulação para Tech Lead. |
| Analista de requisitos | 2026-11-30T13:05:39+00:00 | A proposta respeita o escopo do exemplo e os vínculos aprovados. | Aceite registrado na simulação para Analista de requisitos. |
| Arquiteto de software | 2026-11-30T13:05:39+00:00 | A proposta respeita o escopo do exemplo e os vínculos aprovados. | Aceite registrado na simulação para Arquiteto de software. |
| Designer de interface | 2026-11-30T13:05:39+00:00 | A proposta respeita o escopo do exemplo e os vínculos aprovados. | Aceite registrado na simulação para Designer de interface. |
| Desenvolvedor de lógica de negócio | 2026-11-30T13:05:39+00:00 | A proposta respeita o escopo do exemplo e os vínculos aprovados. | Aceite registrado na simulação para Desenvolvedor de lógica de negócio. |
| Desenvolvedor de interface | 2026-11-30T13:05:39+00:00 | A proposta respeita o escopo do exemplo e os vínculos aprovados. | Aceite registrado na simulação para Desenvolvedor de interface. |
| Engenheiro de testes | 2026-11-30T13:05:39+00:00 | A proposta respeita o escopo do exemplo e os vínculos aprovados. | Aceite registrado na simulação para Engenheiro de testes. |
| Gerente de projeto | 2026-11-30T13:05:39+00:00 | A proposta respeita o escopo do exemplo e os vínculos aprovados. | Aceite registrado na simulação para Gerente de projeto. |
| Redator técnico | 2026-11-30T13:05:39+00:00 | A proposta respeita o escopo do exemplo e os vínculos aprovados. | Aceite registrado na simulação para Redator técnico. |
