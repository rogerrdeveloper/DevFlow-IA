"""Propostas preliminares a partir do briefing e dos artefatos já conhecidos."""

from agents import (
    ITEM, MAX_ITEMS, ORDER, ROLES, SECTIONS, assign_item_ids, checked_text, clip,
    known_items, missing_types, parse_output, provisional_rnf, qa_matrix, qa_supplement,
    resolve_item_ref, unpack_required, validate_item_fields,
)
from qa import validate_scenario


# Modelos de planejamento. Decisões sobre produto continuam sujeitas ao aceite do cliente.
TEMPLATES = {
    "lead": {
        "PLANO": ("Escopo e critérios de saída",
                  "Delimitar o primeiro fluxo do projeto a partir do briefing: {brief}",
                  "Conferir com o cliente o objetivo, o resultado esperado e os itens que ficam fora do escopo."),
    },
    "requirements": {
        "RF": ("Jornada principal do briefing",
               "Identificar o ator, a ação principal e seu resultado neste recorte do briefing: {brief}",
               "Demonstrar o fluxo principal descrito no briefing e confirmar que o resultado atende à necessidade do usuário."),
        # O RNF é derivado do primeiro RF recuperado ou do RF acima.
    },
    "architecture": {
        "ADR": ("Alternativas para o fluxo principal",
                "Comparar a opção mais simples para {anchor} com as alternativas necessárias se houver integrações ou persistência.",
                "Registrar a opção escolhida, suas consequências e como ela permite verificar o critério do requisito."),
        "MODULO": ("Responsabilidades do fluxo principal",
                   "Delimitar entradas, saídas, dependências e o componente responsável por {anchor}.",
                   "Conferir se cada responsabilidade tem um dono e se as passagens entre componentes estão descritas."),
    },
    "ux": {
        "JORNADA": ("Caminho principal e recuperação",
                    "Esboçar como o usuário inicia, acompanha e conclui {anchor}. Se houver interface, incluir o estado de erro e como retomar.",
                    "Percorrer a jornada e conferir se o resultado e a recuperação ficam claros para o usuário."),
    },
    "business": {
        "REGRA": ("Validação do fluxo principal",
                  "Traduzir os critérios de {anchor} em entradas aceitas, transições permitidas e resultados esperados.",
                  "Demonstrar uma entrada aceita e uma recusada, explicando o estado após cada operação."),
        "CONTRATO": ("Entradas, saídas e erros",
                     "Descrever o contrato de {anchor} com dados recebidos, resultado e indicação de falha quando aplicável.",
                     "Verificar se quem usa o contrato consegue distinguir sucesso, entrada inválida e falha operacional."),
    },
    "frontend": {
        "COMP": ("Interação principal e seus estados",
                 "Separar os componentes ou pontos de interação que apresentam {anchor}. Incluir retorno de sucesso e caminhos de erro aplicáveis.",
                 "Conferir se cada interação corresponde à jornada e ao contrato aprovados e informa seu resultado."),
    },
    "pm": {
        "MARCO": ("Homologação do fluxo prioritário",
                  "Planejar uma entrega verificável para {anchor}, com preparação, validação e aceite humano. Confirmar dependências antes de estimar datas.",
                  "Registrar o responsável e demonstrar a entrega frente aos requisitos e cenários aprovados."),
        "RISCO": ("Pendências para a primeira entrega",
                  "Reunir as premissas e decisões em aberto que podem afetar {anchor}.",
                  "Atribuir responsável e condição de resolução às pendências materiais antes de fechar o plano."),
    },
    "writer": {
        "SINTESE": ("Próximas decisões do projeto",
                    "Consolidar o que foi aprovado para {anchor}, apontar as ressalvas registradas e indicar o que precisa de confirmação.",
                    "Conferir a síntese com as contribuições aprovadas, a rastreabilidade e o histórico de aceites."),
    },
}

REQUIRES_LINK = {"architecture", "ux", "business", "frontend"}


def reusable_items(draft, key, known):
    items = []
    source = draft.get("items", [])
    source = list(source) if isinstance(source, list) else []
    slots = draft.get("required_items")
    if isinstance(slots, dict):
        for category, item in slots.items():
            try:
                source.extend(unpack_required({category: item}, ROLES[key][2]))
            except ValueError:
                continue
    # O rascunho do modelo tem até seis itens. O limite adicional protege o
    # complemento quando o material recuperado já veio de uma proposta parcial.
    for raw in source[:MAX_ITEMS]:
        if not isinstance(raw, dict) or set(raw) != set(ITEM["required"]):
            continue
        item = dict(raw)
        refs = item["refs"]
        if isinstance(refs, list):
            resolved = (resolve_item_ref(ref.strip(), known) for ref in refs[:12] if isinstance(ref, str))
            item["refs"] = [ref for ref in resolved if ref in known]
        try:
            validate_item_fields(item, known, normalize=True)
            assign_item_ids([item], {*known, *(i["id"] for i in items)}, ROLES[key][1])
            if key == "qa" and item["id"].startswith("TESTE-"):
                validate_scenario(item)
        except (TypeError, ValueError):
            continue
        items.append(item)
    return items


def preliminary_draft(project, raw=None):
    key = ORDER[project["step"]]
    known = known_items(project)
    base = project["work"].get("partial")
    if base is not None:
        items = [dict(item) for item in base["items"]]
    else:
        if not isinstance(raw, dict) or raw.get("status") != "proposal":
            raw = project["work"].get("previous")
        items = reusable_items(raw, key, known) if isinstance(raw, dict) and raw.get("status") == "proposal" else []
    requirements = project["approved"].get("requirements", {}).get("proposal", {}).get("items", [])
    anchor = next((item for item in requirements if item["id"].startswith("RF-")), None)
    links = [anchor["id"]] if anchor else list(known)[:1]
    data = dict(
        status="proposal", title="Proposta preliminar · " + ROLES[key][0],
        summary=(f"{SECTIONS[key]}. Revisão humana pendente. Os pontos sugeridos devem ser conferidos "
                 "com o briefing e as decisões aceitas nas etapas anteriores."),
        items=items, assumptions=[], risks=["A entrega preliminar requer revisão humana dos pontos sugeridos."],
        questions=[],
    )
    if base is not None:
        data.update(summary=base["summary"], assumptions=list(base["assumptions"]),
                    risks=[*base["risks"][:4], *data["risks"]])
    if key == "qa":
        if not items:
            data["items"] = qa_matrix(project)["items"]
        else:
            covered = {ref for item in items if item["id"].startswith("TESTE-") for ref in item["refs"]}
            data["items"] += qa_supplement(project, items, {item["id"] for item in requirements} - covered)
        return parse_output(project, data)

    missing = list(missing_types(key, data))
    if key in REQUIRES_LINK and requirements and not any(known.get(ref) == "requirements" for i in items for ref in i["refs"]):
        # Um novo item contextualiza o vínculo. Preserve os vínculos já informados.
        if not missing and len(items) < MAX_ITEMS:
            missing.append(ROLES[key][2][0])
        elif not missing:
            items[0]["refs"] = [*items[0]["refs"][:11], *links]
            data["risks"][-1] = "Confirme o vínculo preliminar com o requisito e a aplicabilidade da proposta."
    wording = {"brief": clip(" ".join(project["briefing"].split()), 330),
               "anchor": f'{anchor["id"]} ({clip(" ".join(anchor["title"].split()), 105)})' if anchor else "o fluxo do briefing"}
    for category in missing:
        if category == "RNF":
            item = {**provisional_rnf(data)["required_items"]["RNF"], "id": "RNF"}
        else:
            title, detail, acceptance = TEMPLATES[key][category]
            item = dict(id=category, title="Proposta a validar · " + title,
                        detail=detail.format_map(wording), acceptance=acceptance,
                        refs=links)
        if len(items) == MAX_ITEMS:
            # A gramática original limita a proposta a seis. Uma resposta fora
            # desse limite pode encher a lista com itens de uma única categoria.
            # Reserve lugar para a categoria obrigatória, mantendo os demais itens.
            counts = {}
            for current in items:
                kind = current["id"].split("-", 1)[0]
                counts[kind] = counts.get(kind, 0) + 1
            index = next(i for i in range(len(items) - 1, -1, -1)
                         if (kind := items[i]["id"].split("-", 1)[0]) not in ROLES[key][2] or counts[kind] > 1)
            del items[index]
        assign_item_ids([item], {*known, *(i["id"] for i in items)}, ROLES[key][1])
        items.append(item)
    return parse_output(project, data)
