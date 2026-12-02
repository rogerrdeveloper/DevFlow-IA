"""Gera o workflow importável a partir da lista canônica de agentes."""

import json
from pathlib import Path
import sys
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from agents import ROLES

BASE = "http://127.0.0.1:8788"
NODES = []
LINKS = {}


def node(name, kind, version, position, parameters, **extras):
    NODES.append(dict(
        parameters=parameters,
        id=str(uuid5(NAMESPACE_URL, "devflow-ai/n8n/" + name)),
        name=name, type=kind if kind.startswith("@") else "n8n-nodes-base." + kind,
        typeVersion=version, position=position, **extras,
    ))
    return name


def connect(source, *unique_targets):
    LINKS[source] = {"main": [[{"node": target, "type": "main", "index": 0}] for target in unique_targets]}


def http(name, position, url, body=None, options=None, headers=None, **extras):
    params = dict(method="POST" if body is not None else "GET", url=url,
                  options=options or {"timeout": 15000})
    if body is not None:
        params.update(sendBody=True, specifyBody="json", jsonBody=body)
    if headers is not None:
        params.update(sendHeaders=True, specifyHeaders="json", jsonHeaders=headers)
    return node(name, "httpRequest", 4.2, position, params, **extras)


chat = node("Receber briefing pelo chat", "@n8n/n8n-nodes-langchain.chatTrigger", 1.3, [20, -400],
            {"public": True, "initialMessages": "Envie o briefing para a equipe DevFlow AI.",
             "options": {"title": "DevFlow AI", "subtitle": "Planejamento de software com revisão humana"}},
            webhookId=str(uuid5(NAMESPACE_URL, "devflow-ai/chat")))
chat_body = "={{ JSON.stringify({ chatInput: $json.chatInput }) }}"
connect(chat, http("Registrar briefing no DevFlow", [300, -400], BASE + "/chat", chat_body))

schedule = node("Processar fila a cada 10 segundos", "scheduleTrigger", 1.2, [20, 0],
                {"rule": {"interval": [{"field": "cronExpression", "expression": "*/10 * * * * *"}]}})
manual = node("Processar uma tarefa agora", "manualTrigger", 1, [20, 240], {})
claim = http("Reservar tarefa", [240, 100], BASE + "/worker/claim", "{}")
connect(schedule, claim)
connect(manual, claim)
filter_ = node("Aguardar se a fila estiver vazia", "code", 2, [470, 100],
               {"jsCode": "return $input.all().filter(item => item.json.job === true);"})
connect(claim, filter_)
names = list(ROLES) + ["discover"]
router = node("Distribuir para o especialista", "switch", 3.2, [700, 100],
              {"mode": "expression", "numberOutputs": len(names),
               "output": "={{ " + json.dumps(names) + ".indexOf($json.role) }}"})
connect(filter_, router)
request_options = {"timeout": "={{ $json.timeout }}",
                   "response": {"response": {"fullResponse": True, "neverError": True, "responseFormat": "text"}},
                   "redirect": {"redirect": {"followRedirects": False}}}
headers = "={{ JSON.stringify($json.headers) }}"
agents = [
    http(role[0], [990, -170 + index * 135], "={{ $json.url }}", "={{ JSON.stringify($json.payload) }}",
         request_options, headers, onError="continueRegularOutput",
         notesInFlow=False, notes="Persona e contrato em app/agents.py. O n8n executa a inferência local.")
    for index, role in enumerate(ROLES.values())
]
discover = http("Descobrir Qwen no LM Studio", [990, -305], "={{ $json.url }}",
                options=request_options, headers=headers, onError="continueRegularOutput")
connect(router, *agents, discover)
submit = http("Registrar resultado e decidir próximo estado", [1300, 375], BASE + "/worker/submit",
              "={{ JSON.stringify({ project_id: $('Reservar tarefa').first().json.project_id, " +
              "lease: $('Reservar tarefa').first().json.lease, role: $('Reservar tarefa').first().json.role, " +
              "status: $json.statusCode ?? 0, body: $json.body ?? $json.data ?? null }) }}")
for name in (*agents, discover):
    connect(name, submit)

workflow = dict(name="DevFlow AI | Equipe de desenvolvimento", nodes=NODES, connections=LINKS,
                active=False, settings={"executionOrder": "v1", "timezone": "America/Sao_Paulo",
                "saveDataSuccessExecution": "none", "saveDataErrorExecution": "none",
                "saveManualExecutions": False, "saveExecutionProgress": False}, pinData={}, tags=[])

if __name__ == "__main__":
    (ROOT / "n8n" / "DevFlow_AI.json").write_text(
        json.dumps(workflow, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
