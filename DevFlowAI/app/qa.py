"""Instruções de QA e cenários de contingência derivados do aceite aprovado."""

import re

# Referências: https://cucumber.io/docs/gherkin/reference/
#              https://playwright.dev/docs/best-practices
DRAFT_GUIDE = (
    "Gere um plano que outra pessoa consiga executar. Use a matriz de requisitos aprovada: "
    "escreva casos para os critérios de aceite e inclua os IDs correspondentes em refs, inclusive RNF. "
    "Cada TESTE tem título específico e detail com duas linhas: 'Dado <estado inicial com papel e dados necessários>' "
    "e 'Quando <ação concreta>'. Em acceptance use 'Então <resultado observável e onde verificar>'. "
    "Exemplo de forma: Dado um cliente autenticado e uma vaga livre; Quando confirmar essa vaga; "
    "Então a tela exibe a confirmação e a agenda mostra uma só reserva. Adapte ao briefing real. "
    "Priorize jornada principal e riscos aprovados, como limites, permissões, concorrência ou recuperação, "
    "quando aplicáveis. Agrupe requisitos apenas se o resultado permitir verificar todos eles. "
    "Use dados fictícios isolados e verifique saídas visíveis, estado persistido ou contratos aprovados. "
    "Dados de teste e parâmetros operacionais não bloqueiam o plano. Se uma regra ou meta não estiver decidida, "
    "registre a dependência e diga que evidência medir, sem inventar a decisão. "
    "Ao revisar, preserve os casos válidos e corrija a condição, ação, evidência ou cobertura apontada. "
    "Descreva testes planejados, sem alegar execução."
)

REVIEW_GUIDE = (
    "Avalie cada TESTE pelo estado inicial, ação e resultado observável frente ao aceite aprovado. "
    "Vínculos em refs indicam intenção de cobertura; confira se o resultado esperado demonstra o requisito. "
    "Bloqueie apenas por defeito material: contradição com decisão aprovada, critério obrigatório sem cenário "
    "que o demonstre ou cenário sem ação/resultado verificável. Para request_changes, cada finding começa "
    "com um ID existente de TESTE, RF ou RNF e explica o defeito e a correção necessária. "
    "Exemplo: 'TESTE-01: o RNF-01 exige uma única confirmação; verifique a contagem de reservas após as duas tentativas'. "
    "Sugestões de ferramenta, massa, prioridade e regras ainda indefinidas podem entrar como observações "
    "ou riscos em recommend_approval. Nunca peça esclarecimento nem atribua resultados a testes futuros."
)

_WHEN = re.compile(r"(?:^|[\s,;])quando\s+(.+)", re.I | re.S)
_THEN = re.compile(r"(?:^|[\s,;])ent[aã]o\s+(.+)", re.I | re.S)
_GIVEN = re.compile(r"^dad[oa]s?\s+(.+)", re.I | re.S)
_ACTION = re.compile(r"^\s*dad[oa]s?(?:\s+|:\s*)\S.*(?:\n|[;,])\s*quando(?:\s+|:\s*)\S", re.I | re.S)
_EXPECTED = re.compile(r"^ent[aã]o(?:\s+|:\s*)\S", re.I)


def validate_scenario(item):
    if not _ACTION.search(item["detail"]) or not _EXPECTED.search(item["acceptance"]):
        raise ValueError(f"{item['id']}: descreva Dado e Quando em detail e Então em acceptance.")


def approved_scenario(requirement):
    """Reaproveita passos explícitos e preserva a evidência mesmo em critérios livres."""
    criterion = requirement["acceptance"]
    description = requirement["detail"]
    then = _THEN.search(criterion)
    before_then = criterion[:then.start()].rstrip(" ,;") if then else criterion
    when = _WHEN.search(before_then)
    given = _GIVEN.match(before_then[:when.start()].rstrip(" ,;") if when else "")
    if when and then:
        setup = given[1] if given else f"o contexto aprovado de {requirement['id']}"
        return f"Dado {setup}\nQuando {when[1]}", f"Então {then[1]}"
    # Critérios antigos também podem ser imperativos ou misturar estado e resultado.
    # Conserva-os integralmente e explicita a operação a testar pela descrição aprovada.
    detail = (f"Dado um cenário isolado para {requirement['title']}\n"
              f"Quando verificar o comportamento descrito neste requisito: {description}")
    return (detail if len(detail) <= 850 else description,
            f"Então {criterion}" if len(criterion) <= 644 else criterion)
