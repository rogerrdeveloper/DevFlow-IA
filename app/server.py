"""Servidor local do painel e API privada usada pelo n8n."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
import threading
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from agents import ORDER, ROLES
from demo import response as demo_response
from engine import Engine, Problem, dumps
from report import to_html, to_markdown

ROOT = Path(__file__).resolve().parent
PROJECT_URL = re.compile(r"/api/projects/([a-f0-9]{32})(?:/(action|audit|report\.md|report\.html))?")
DASHBOARD_URL = "http://localhost:8787"
EXAMPLE = (ROOT.parent / "examples" / "01-barbearia.txt").read_text(encoding="utf-8").strip()
FONTS = frozenset({"rubik-bold.ttf", "open-sans-regular.ttf", "open-sans-semibold.ttf"})
ASSET_CACHE = "private, max-age=3600"


def handler(engine, internal=False):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def deliver(self, value, status=200, content_type="application/json; charset=utf-8", attachment="",
                    etag="", cache_control="no-store"):
            data = value if isinstance(value, bytes) else (
                dumps(value) if content_type.startswith("application/json") else value).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", cache_control)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            if attachment:
                self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
            if etag:
                self.send_header("ETag", etag)
            self.end_headers()
            self.wfile.write(data)

        def body(self, limit=256_000):
            if self.headers.get_content_type() != "application/json":
                raise Problem(415, "Use Content-Type application/json.")
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= limit:
                    raise Problem(413, "Corpo vazio ou acima do limite.")
                value = json.loads(self.rfile.read(length))
            except (ValueError, UnicodeDecodeError) as error:
                raise Problem(400, "JSON de entrada inválido.") from error
            if not isinstance(value, dict):
                raise Problem(422, "A entrada deve ser um objeto JSON.")
            return value

        def do_GET(self):
            self.route("GET")

        def do_POST(self):
            self.route("POST")

        def route(self, method):
            url = urlparse(self.path)
            try:
                if internal:
                    if self.headers.get("Host", "") not in {"localhost:8788", "127.0.0.1:8788"}:
                        raise Problem(403, "A API do n8n é acessível pelo endereço local.")
                    if self.headers.get("Origin") is not None:
                        raise Problem(403, "A API do n8n aceita chamadas diretas do processo local.")
                    self.worker_route(method, url.path)
                else:
                    if self.headers.get("Host", "") not in {"localhost:8787", "127.0.0.1:8787"}:
                        raise Problem(403, "Abra o painel em localhost:8787.")
                    origin = self.headers.get("Origin")
                    if method == "POST" and origin not in (None, DASHBOARD_URL, "http://127.0.0.1:8787"):
                        raise Problem(403, "Origem da solicitação inválida.")
                    self.dashboard_route(method, url.path, parse_qs(url.query))
            except Problem as error:
                self.deliver({"error": str(error)}, error.status)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:
                self.log_error("Falha interna em %s", url.path)
                self.deliver({"error": "Falha local inesperada ao processar a solicitação."}, 500)

        def worker_route(self, method, path):
            if method == "GET" and path == "/health":
                self.deliver({"status": "ok", "mode": engine.mode})
                return
            if method != "POST":
                raise Problem(404, "Rota inválida.")
            data = self.body()
            if path == "/worker/claim":
                self.deliver(engine.claim())
            elif path == "/worker/submit":
                self.deliver(engine.submit(data))
            elif path == "/chat":
                self.deliver(self.chat(data))
            elif path == "/v1/chat/completions" and engine.mode == "demo":
                role = self.headers.get("X-DevFlow-Role", "")
                phase = self.headers.get("X-DevFlow-Phase", "")
                if role not in ROLES or phase not in {"draft", "review", "patch", "complement"}:
                    raise Problem(422, "Papel ou fase inválida na demonstração.")
                context = json.loads(data["messages"][-1]["content"])
                approved_ids = context["catalogo_ids_aprovados"]
                if phase == "patch":
                    item = context["itens_editaveis"][0]
                    output = dict(edits=[dict(id=item["id"], field="title",
                                              value="Revisão do exemplo — " + item["title"][:110])],
                                  additions=[], removals=[])
                elif phase == "complement":
                    missing = set(context["tipos_ausentes"])
                    by_type = {}
                    for item in demo_response(role, "draft", approved_ids)["items"]:
                        category = item["id"].split("-", 1)[0]
                        if category in missing and category not in by_type:
                            by_type[category] = {k: v for k, v in item.items() if k != "id"}
                    output = {"required_items": by_type}
                else:
                    output = demo_response(role, phase, approved_ids)
                self.deliver({"choices": [{"finish_reason": "stop",
                                           "message": {"content": dumps(output)}}]})
            else:
                raise Problem(404, "Rota inválida.")

        def chat(self, data):
            message = data.get("chatInput", "")
            if not isinstance(message, str):
                return {"output": "Envie seu briefing como texto."}
            message = message.strip()
            if message.lower() == "/ajuda" or not message:
                return {"output": f"Envie um briefing com objetivo, público e regras. Acompanhe as aprovações em {DASHBOARD_URL}."}
            if message.lower().startswith("/status"):
                project_id = message.split(maxsplit=1)[-1]
                try:
                    p = engine.get(project_id)
                except Problem:
                    return {"output": "Use /status seguido do ID completo do seu projeto."}
                role = ROLES[ORDER[p["step"]]][0]
                return {"output": f'Status: {p["status"]}. Etapa: {role}. {DASHBOARD_URL}/#project={p["id"]}'}
            try:
                p = self.create_project(message, "", uuid4().hex)
            except Problem as error:
                return {"output": str(error)}
            return {"output": f'Briefing recebido pelo DevFlow AI. [Acompanhar e aprovar etapas]({DASHBOARD_URL}/#project={p["id"]})'}

        def create_project(self, briefing, title, request_id):
            if engine.mode == "demo" and (not isinstance(briefing, str) or briefing.strip() != EXAMPLE):
                raise Problem(422, "A demonstração usa o caso da barbearia. Escolha Usar exemplo da barbearia no painel.")
            if engine.mode == "demo" and not title:
                title = "Agenda da barbearia"
            return engine.create(briefing, title, request_id)

        def dashboard_route(self, method, path, query):
            if method == "GET" and path.startswith("/fonts/"):
                font = path.removeprefix("/fonts/")
                if font not in FONTS:
                    raise Problem(404, "Fonte não encontrada.")
                self.deliver((ROOT / "fonts" / font).read_bytes(), content_type="font/ttf", cache_control=ASSET_CACHE)
                return
            if method == "GET" and path == "/logo.png":
                self.deliver((ROOT / "logo.png").read_bytes(), content_type="image/png", cache_control=ASSET_CACHE)
                return
            if method == "POST" and path == "/api/audit/import":
                project, imported = engine.import_audit(self.body(8_000_000))
                self.deliver({"project": Engine.public(project), "imported": imported}, 201 if imported else 200)
                return
            if method == "GET" and path in ("/", "/style.css", "/app.js"):
                file, type_ = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
                               "/app.js": ("ui.js", "text/javascript")}[path]
                self.deliver((ROOT / file).read_text(encoding="utf-8"), content_type=type_ + "; charset=utf-8")
                return
            if method == "GET" and path == "/api/meta":
                self.deliver({"roles": [{"key": key, "name": ROLES[key][0]} for key in ORDER],
                              "mode": engine.mode, "example": EXAMPLE})
                return
            if path == "/api/projects":
                if method == "GET":
                    self.deliver({"projects": engine.projects()})
                else:
                    data = self.body()
                    p = self.create_project(data.get("briefing"), data.get("title"), data.get("request_id"))
                    self.deliver(Engine.public(p), 201)
                return
            match = PROJECT_URL.fullmatch(path)
            if not match:
                raise Problem(404, "Página não encontrada.")
            project_id, resource = match.groups()
            if method == "POST" and resource == "action":
                data = self.body()
                p = engine.act(project_id, data.get("action"), data.get("rev"), data.get("request_id"),
                               data.get("note", ""), data.get("target"))
                self.deliver(Engine.public(p))
            elif method == "GET" and resource != "action":
                p = engine.get(project_id)
                if resource == "audit":
                    self.deliver(Engine.public(p), attachment=f"devflow-{project_id[:8]}-auditoria.json")
                elif resource in {"report.md", "report.html"}:
                    if p["status"] != "complete":
                        raise Problem(409, "O relatório é liberado após a aprovação de todas as etapas.")
                    stem = f"devflow-{project_id[:8]}"
                    if resource.endswith(".md"):
                        self.deliver(to_markdown(p), content_type="text/markdown; charset=utf-8", attachment=f"{stem}.md")
                    else:
                        attachment = f"{stem}.html" if query.get("download") == ["1"] else ""
                        self.deliver(to_html(p), content_type="text/html; charset=utf-8", attachment=attachment)
                else:
                    tag = f'"{p["rev"]}"'
                    if self.headers.get("If-None-Match") == tag:
                        self.deliver(b"", 304, etag=tag)
                    else:
                        self.deliver(Engine.public(p), etag=tag)
            else:
                raise Problem(405, "Método não aceito nessa rota.")

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Executa o servidor local do DevFlow AI.")
    parser.add_argument("--demo", action="store_const", const="demo", help="Usa respostas de demonstração.")
    args = parser.parse_args()
    try:
        engine = Engine.from_env(args.demo)
        with ThreadingHTTPServer(("127.0.0.1", 8788), handler(engine, internal=True)) as worker:
            with ThreadingHTTPServer(("127.0.0.1", 8787), handler(engine)) as dashboard:
                print(f"DevFlow AI pronto ({engine.mode}). Painel local em {DASHBOARD_URL}", flush=True)
                thread = threading.Thread(target=worker.serve_forever, daemon=True)
                thread.start()
                try:
                    dashboard.serve_forever()
                except KeyboardInterrupt:
                    pass
                finally:
                    worker.shutdown()
    except (OSError, ValueError) as error:
        print(f"DevFlow: falha ao iniciar nas portas 8787/8788 ou ler a configuração. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
