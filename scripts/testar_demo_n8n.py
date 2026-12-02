"""Prova de ponta a ponta da instalação local com o workflow publicado e o modo demo."""

import json
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

BASE = "http://127.0.0.1:8787/api"


def call(path, data=None):
    body = json.dumps(data).encode("utf-8") if data is not None else None
    request = Request(BASE + path, data=body, headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=10) as r:
            return json.load(r) if r.headers.get_content_type() == "application/json" else r.read().decode()
    except HTTPError as error:
        raise RuntimeError(f"HTTP {error.code}: {error.read().decode()}") from error


def main():
    meta = call("/meta")
    if meta["mode"] != "demo":
        raise SystemExit("Este teste aprova respostas fixas. Inicie o modo demo antes de executá-lo.")
    project = call("/projects", {"briefing": meta["example"], "title": "Teste de integração n8n",
                                 "request_id": uuid4().hex})
    path = "/projects/" + project["id"]
    deadline = time.monotonic() + 330
    for index, role in enumerate(meta["roles"]):
        while time.monotonic() < deadline:
            project = call(path)
            if project["status"] == "failed":
                raise SystemExit(project["work"]["error"])
            if project["step"] == index and project["status"] == "review":
                break
            time.sleep(1)
        else:
            raise SystemExit("A fila não chegou à próxima aprovação no prazo. Confira o workflow publicado e os serviços.")
        project = call(path + "/action", {"action": "approve", "rev": project["rev"], "request_id": uuid4().hex,
                                         "note": "Aceite do teste automatizado com respostas de demonstração."})
        print(f"{index + 1}/9 · {role['name']} aprovado", flush=True)
    report = call(path + "/report.html")
    if project["status"] != "complete" or project["jobs"] != 17 or "Matriz de rastreabilidade" not in report:
        raise SystemExit("A execução terminou sem o relatório e os registros esperados.")
    print(f"OK · http://localhost:8787/#project={project['id']}", flush=True)


if __name__ == "__main__":
    main()
