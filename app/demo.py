"""Respostas fixas do cenário de demonstração. Não são outputs de inferência."""

from agents import SECTIONS


DATA = {
    "lead": ("Planejar um MVP de agendamento com garantia de exclusividade por agenda, operação pela gerência e experiência acessível em celular.", [
        ("PLANO-01", "Escopo de entrega", "Especificar atendimento, agendas e bloqueios. Reservar pagamentos e mensageria para nova discussão. Usar exclusividade do horário como foco de arquitetura e testes.", "A equipe valida jornadas, entregas e riscos antes da implementação.", []),
        ("CRITERIO-01", "Condições de saída", "Consolidar decisão de concorrência, acesso por papel, aceite de acessibilidade e matriz de requisitos com cenários.", "Cada requisito tem caso de teste planejado e o cliente aprova as decisões.", []),
    ]),
    "requirements": ("O cliente escolhe e mantém horários. A gerência controla indisponibilidades e exceções. A agenda mantém um resultado consistente sob disputa.", [
        ("RF-01", "Consultar e reservar", "Clientes consultam vagas, reservam um horário e recebem confirmação ou alternativas se a vaga mudou.", "Dada uma vaga livre, quando reservada com sucesso, então a agenda registra uma confirmação e a tela exibe seu estado.", ["PLANO-01"]),
        ("RF-02", "Remarcar, cancelar e bloquear", "Clientes podem remarcar ou cancelar até duas horas antes. A gerência bloqueia períodos e pode cancelar em exceções com motivo registrado.", "Dado um cancelamento dentro da janela proibida, a ação do cliente é recusada e a exceção da gerência exige motivo.", ["PLANO-01"]),
        ("RNF-01", "Exclusividade da vaga", "Reservas concorrentes para o mesmo barbeiro e intervalo devem produzir no máximo uma confirmação.", "Dadas duas confirmações concorrentes para a mesma vaga, exatamente uma vence se não houver outro conflito, e a outra recebe alternativas.", ["CRITERIO-01"]),
        ("RNF-02", "Acesso por celular e teclado", " O fluxo deve funcionar em telas estreitas e permitir selecionar horários, preencher dados e confirmar por teclado.", "Concluir uma reserva com teclado em largura de 360 px, com foco identificável e mensagens associadas ao campo.", ["CRITERIO-01"]),
    ]),
    "architecture": ("Uma aplicação modular e um banco transacional mantêm agenda, reservas e autorizações consistentes.", [
        ("ADR-01", "Persistência com garantia de exclusividade", "Alternativas avaliadas: checagem somente na tela e gravação serializada por agenda. Adotar garantia no armazenamento e transação para alterações. A transação aumenta a coordenação no banco e elimina confirmação duplicada.", "Uma corrida de gravação termina com apenas uma reserva ativa para a vaga.", ["RF-01", "RNF-01"]),
        ("MODULO-01", "Agenda, reservas e gerência", "Separar catálogo de vagas, operações da reserva e administração. Persistir a trilha de mudanças com autor, horário e motivo quando obrigatório.", "Cada fronteira tem responsabilidade e estados definidos, e a auditoria registra a exceção de gerência.", ["RF-02"]),
    ]),
    "ux": ("A jornada conduz da escolha do barbeiro e horário até a confirmação. Caso haja disputa, a pessoa volta à seleção com alternativas e mantém os dados preenchidos.", [
        ("JORNADA-01", "Reserva e recuperação", "Selecionar barbeiro e dia, escolher horário, revisar dados e confirmar. Se a vaga for ocupada, exibir mensagem junto às alternativas e devolver o foco ao título do grupo de horários.", "A reserva é compreensível em celular e o fluxo de recuperação funciona por teclado.", ["RF-01", "RNF-02"]),
        ("TELA-01", "Agenda da gerência", "Exibir períodos e estados por barbeiro. Pedir confirmação ao bloquear e motivo ao cancelar como exceção.", "A gerência identifica sobreposições de períodos e confirma ações com contexto.", ["RF-02"]),
    ]),
    "business": ("As regras da agenda são checadas no servidor, incluindo gravações simultâneas e autorização por operação.", [
        ("REGRA-01", "Reserva e remarcação atômicas", "Confirmar no servidor a disponibilidade para o barbeiro. Remarcar preserva o horário anterior se a nova vaga falhar. Repetir a mesma solicitação não deve criar outra reserva.", "A agenda guarda apenas a reserva vencedora, e a remarcação recusada preserva a reserva anterior.", ["RF-01", "RNF-01", "ADR-01"]),
        ("REGRA-02", "Cancelamento com auditoria", "Calcular o limite pelo horário da reserva no fuso da operação. Aceitar ao menos duas horas de antecedência na regra proposta. Gerente exige justificativa. Bloqueio conflitante vai para confirmação operacional sem cancelamento implícito.", "Testar exatamente duas horas de antecedência, um segundo antes do limite e a exceção com e sem motivo.", ["RF-02"]),
        ("CONTRATO-01", "Contrato de disponibilidade e reserva", "A consulta recebe barbeiro e dia. A reserva recebe vaga, cliente e identificador da solicitação. Retornar confirmação, recusa de autorização, dado inválido ou conflito com alternativas.", "O consumidor consegue reagir ao erro sem perder dados; conflito se distingue de falha de conexão.", ["RF-01", "RNF-01"]),
    ]),
    "frontend": ("Interfaces reutilizáveis apresentam a agenda e preservam o estado do usuário quando a disponibilidade muda.", [
        ("COMP-01", "Seletor de agenda acessível", "Usar controles nativos de data e grupo de horários navegável por teclado. Tratar vazio, carregamento, erro de consulta, seleção e atualização de vagas.", "Foco visível, mensagens anunciadas e fluxo legível na largura mínima definida.", ["RF-01", "RNF-02", "JORNADA-01"]),
        ("INTEG-01", "Formulários e resultado", "Enviar a confirmação com identificador estável. Desativar confirmação enquanto em andamento, preservar dados no erro e atualizar opções em caso de conflito. Exibir justificativa de gerência quando exigida.", "Verificar confirmação, colisão, erro recuperável e cancelamento excepcional no navegador.", ["RF-02", "RNF-01", "CONTRATO-01"]),
    ]),
    "qa": ("A estratégia combina testes de regra, integração transacional e jornadas no navegador, com massa de dados isolada.", [
        ("TESTE-01", "Reserva concorrente e recuperação", "Dado dois clientes e uma vaga livre\nQuando ambos confirmarem a mesma vaga simultaneamente", "Então uma resposta confirma a reserva, a outra oferece horários alternativos e a agenda tem um só registro ativo para a vaga.", ["RF-01", "RNF-01", "REGRA-01"]),
        ("TESTE-02", "Cancelamento no limite de antecedência", "Dado duas reservas distintas, a duas horas e a uma hora da sessão\nQuando o cliente tentar cancelar cada reserva", "Então a agenda registra o cancelamento da primeira e a segunda continua ativa com recusa visível ao cliente.", ["RF-02", "REGRA-02"]),
        ("TESTE-03", "Reserva móvel com teclado e erro de rede", "Dado um navegador com 360 px de largura e uma vaga livre\nQuando o cliente preencher e confirmar por teclado, receber um erro de conexão e tentar de novo", "Então o foco permanece visível, a mensagem está associada ao campo quando aplicável, os dados são preservados e só uma confirmação fica registrada.", ["RF-01", "RNF-02", "COMP-01"]),
        ("TESTE-04", "Exceção de cancelamento pela gerência", "Dado uma gerente autenticada e uma reserva a uma hora da sessão\nQuando ela tentar cancelar sem motivo e repetir indicando o motivo", "Então a primeira tentativa é recusada e a segunda cancela a reserva, com autoria e motivo no registro de auditoria.", ["RF-02", "REGRA-02", "MODULO-01"]),
        ("TESTE-05", "Remarcação para uma vaga ocupada", "Dado um cliente com reserva remarcável e um horário que acaba de ser ocupado\nQuando o cliente tentar remarcar para esse horário", "Então o sistema recusa a remarcação e a agenda mantém o horário original do cliente.", ["RF-02", "REGRA-01"]),
        ("TESTE-06", "Bloqueio de períodos por papel", "Dado um período livre e duas contas de teste, cliente e gerência\nQuando ambas tentarem bloquear o período, primeiro como cliente e depois como gerência", "Então a tentativa do cliente é recusada e o período bloqueado pela gerência sai da lista de vagas.", ["RF-02", "JORNADA-01"]),
    ]),
    "pm": ("Dividir a entrega em base da agenda, jornada de reserva, gerência e homologação. Nomear aprovadores por papel e reavaliar estimativas após validar capacidade.", [
        ("MARCO-01", "Prova de funcionamento da agenda", "Arquitetura e lógica entregam a regra de concorrência antes da integração da confirmação. QA prepara testes determinísticos simultaneamente.", "Encerrar após validar disputa de vaga, remarcação e acesso por papel.", ["RNF-01", "TESTE-01"]),
        ("MARCO-02", "Homologação com usuários", "UX e interface integram recuperação de conflito e operação da gerência. QA valida cenários e a gerência homologa o fluxo em celular.", "Demonstração de reserva por teclado e registro de exceção com motivo.", ["RF-02", "RNF-02", "TESTE-03"]),
        ("RISCO-01", "Política de exceções indefinida", "Definir quem pode liberar períodos bloqueados e acompanhar cancelamentos de exceção. Levantar capacidade e disponibilidade antes de prometer data.", "Responsável de negócio confirma política e registra decisões no início do trabalho.", ["RF-02"]),
    ]),
    "writer": ("A proposta organiza reservas, remarcações, cancelamentos e bloqueios das agendas da barbearia. Um armazenamento transacional reduz a duplicidade de reservas e preserva a marcação existente quando a remarcação falha. A interface prioriza uso no celular e por teclado, com alternativas quando a vaga é disputada. A implementação começa pela exclusividade da agenda, seguida das jornadas e da homologação.", [
        ("SINTESE-01", "Próximas decisões", "Confirmar a política de liberação de horários e a capacidade da equipe. Validar a regra de concorrência antes de expandir o escopo.", "Negócio revisa a política de exceções e QA valida a matriz de cenários para futura execução.", ["MARCO-01", "RISCO-01"]),
    ]),
}


def response(role, phase, approved_ids=None):
    if phase == "review":
        return {"verdict": "recommend_approval", "summary": "A proposta respeita o escopo do exemplo e os vínculos aprovados.", "findings": []}
    summary, rows = DATA[role]
    return {
        "status": "proposal", "title": SECTIONS[role], "summary": summary,
        "items": [dict(id=i, title=t, detail=d, acceptance=a,
                       refs=[ref for ref in r if approved_ids is None or ref in approved_ids])
                  for i, t, d, a, r in rows],
        "assumptions": ["Operação no fuso de Recife."] if role == "business" else [],
        "risks": ["Validar equipe disponível antes de estimar datas."] if role == "pm" else [],
        "questions": [],
    }
