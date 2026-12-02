"""Estado transacional, fila de inferência e aprovação humana do DevFlow."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urlparse
from uuid import uuid4

from agents import (CLARIFYING_ROLES, ORDER, ROLES, MissingCoverage, MissingTypes,
                    clip, complete_draft, may_clarify, merge_patch, messages, missing_types,
                    parse_output, proposal_limit, provisional_rnf, qa_matrix, qa_supplement, unpack_draft)
from audit import restore
from recovery import preliminary_draft


RETRIES = 3
MAX_REVISIONS = 6
MAX_REOPENS = 5
MAX_JOBS = 180
STOPPED = {"complete", "cancelled"}
BUSY = {"queued", "running"}
LIVE_URL = "http://127.0.0.1:1234"
DEMO_URL = "http://127.0.0.1:8788"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
APPROVAL = "recommend_approval"
DEFAULT_OVERRIDE = "Cliente decidiu avançar com a proposta, registrando as pendências do parecer."


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def stamp(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat(timespec="seconds")


def new_work():
    return {
        "phase": "draft", "candidate": None, "review": None, "previous": None,
        "feedback": [], "auto": 0, "revisions": 0, "questions_count": 0, "failures": 0,
        "error": "", "failed_stage": "", "patch": False, "partial": None, "previous_review": None,
    }


def input_text(value, label, minimum, maximum):
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
        raise Problem(422, f"{label} deve ter entre {minimum} e {maximum} caracteres.")
    return value.strip()


def nonce(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{8,90}", value):
        raise Problem(422, "Identificador da solicitação inválido.")
    return value


def strict_json(value):
    def pairs(items):
        parsed = {}
        for key, child in items:
            if key in parsed:
                raise ValueError("A resposta tem propriedades JSON duplicadas.")
            parsed[key] = child
        return parsed

    return json.loads(value, object_pairs_hook=pairs)


def local_config(path):
    """Lê as definições opcionais do DevFlow sem dependências externas."""
    settings = {}
    if not path.is_file():
        return settings
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, equals, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not equals or not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
            raise ValueError(f"Configuração inválida no .env, linha {number}. Use CHAVE=valor.")
        if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
            value = value[1:-1]
        settings[name] = value
    return settings


class Engine:
    def __init__(self, db, mode="live", base=None, model="", token="", timeout=180,
                 max_tokens=2300, clock=time.time):
        self.db, self.clock = str(db), clock
        self.mode = mode
        self.base = (base or (DEMO_URL if mode == "demo" else LIVE_URL)).rstrip("/")
        parsed = urlparse(self.base)
        if (mode not in {"demo", "live"} or parsed.scheme not in {"http", "https"}
                or not parsed.netloc or parsed.username or parsed.password or parsed.query
                or parsed.fragment or parsed.path not in ("", "/v1")):
            raise ValueError("Configure DEVFLOW_MODE e uma URL HTTP(S) base válida para LM Studio.")
        if self.base.endswith("/v1"):
            self.base = self.base[:-3]
        self.model, self.token = model.strip(), token.strip()
        self.timeout, self.max_tokens = timeout, max_tokens
        if not 5 <= timeout <= 600 or not 800 <= max_tokens <= 6000:
            raise ValueError("Use timeout de 5 a 600 s e limite de 800 a 6000 tokens.")
        Path(self.db).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db) as db_conn:
            db_conn.execute("PRAGMA journal_mode=WAL")
            db_conn.executescript("""
                CREATE TABLE IF NOT EXISTS projects(
                    id TEXT PRIMARY KEY, document TEXT NOT NULL,
                    status TEXT NOT NULL, ready REAL NOT NULL, updated REAL NOT NULL,
                    lease TEXT NOT NULL, leased_until REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS projects_queue ON projects(status, ready, updated);
                CREATE TABLE IF NOT EXISTS requests(
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, fingerprint TEXT NOT NULL
                );
            """)

    @classmethod
    def from_env(cls, mode_override=None):
        config = local_config(PROJECT_ROOT / ".env")
        config.update(os.environ)
        mode = mode_override or config.get("DEVFLOW_MODE", "live")
        db = Path(config.get("DEVFLOW_DB") or ".devflow/devflow.sqlite").expanduser()
        timeout = config.get("LM_TIMEOUT_SECONDS", "180")
        max_tokens = config.get("LM_MAX_TOKENS", "2300")
        if not timeout.isdecimal() or not max_tokens.isdecimal():
            raise ValueError("LM_TIMEOUT_SECONDS e LM_MAX_TOKENS precisam ser números inteiros.")
        return cls(PROJECT_ROOT / db, mode, config.get("LM_STUDIO_URL") if mode == "live" else None,
                   config.get("LM_STUDIO_MODEL", ""), config.get("LM_STUDIO_TOKEN", ""),
                   int(timeout), int(max_tokens))

    @contextmanager
    def transaction(self, write=True):
        db = sqlite3.connect(self.db, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def read(self, db, project_id):
        row = db.execute("SELECT document FROM projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise Problem(404, "Projeto não encontrado.")
        return json.loads(row["document"])

    def get(self, project_id):
        with self.transaction(write=False) as db:
            return self.read(db, project_id)

    def projects(self):
        with self.transaction(write=False) as db:
            rows = db.execute("SELECT document FROM projects ORDER BY updated DESC LIMIT 100").fetchall()
        return [{key: p[key] for key in ("id", "title", "status", "step", "updated_at")}
                for row in rows for p in [json.loads(row["document"])]]

    def save(self, db, p):
        p["updated_at"] = stamp(self.clock())
        p["rev"] += 1
        db.execute("""
            INSERT INTO projects(id, document, status, ready, updated, lease, leased_until)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET document=excluded.document, status=excluded.status,
                ready=excluded.ready, updated=excluded.updated, lease=excluded.lease,
                leased_until=excluded.leased_until
        """, (p["id"], dumps(p), p["status"], p["ready"], self.clock(), p["lease"], p["leased_until"]))

    def event(self, p, kind, actor, detail, data=None):
        p["events"].append({
            "seq": len(p["events"]) + 1, "at": stamp(self.clock()), "kind": kind,
            "actor": actor, "step": ORDER[min(p["step"], len(ORDER) - 1)],
            "detail": detail, "data": data,
        })

    @staticmethod
    def replay(db, request_id, fingerprint):
        old = db.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
        if old and old["fingerprint"] != fingerprint:
            raise Problem(409, "O mesmo identificador foi usado para outra solicitação.")
        return old["project_id"] if old else None

    def create(self, briefing, title, request_id):
        briefing = input_text(briefing, "Briefing", 35, 5500)
        title = input_text(title, "Título", 1, 100) if title else clip(briefing.splitlines()[0], 80)
        request_id = nonce(request_id)
        fingerprint = dumps(["create", briefing, title])
        with self.transaction() as db:
            old = self.replay(db, request_id, fingerprint)
            if old:
                return self.read(db, old)
            p = dict(id=uuid4().hex, title=title, briefing=briefing, mode=self.mode,
                     status="queued", step=0, rev=0, jobs=0, reopens=0, work=new_work(),
                     inputs=[], events=[], approved={}, ready=self.clock(), lease="", leased_until=0,
                     created_at=stamp(self.clock()), updated_at="")
            self.event(p, "briefing", "Cliente", "Briefing registrado. O Tech Lead vai definir o plano inicial.")
            self.save(db, p)
            db.execute("INSERT INTO requests VALUES(?, ?, ?)", (request_id, p["id"], fingerprint))
            return p

    def queue(self, p, reset=True, delay=0):
        p.update(status="queued", ready=self.clock() + delay, lease="", leased_until=0)
        if reset:
            p["work"].update(failures=0, error="", failed_stage="")

    def import_audit(self, raw):
        try:
            p = restore(raw, new_work())
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            message = str(error) if isinstance(error, ValueError) else "Estrutura da auditoria inválida."
            raise Problem(422, message) from error
        with self.transaction() as db:
            row = db.execute("SELECT document FROM projects WHERE id=?", (p["id"],)).fetchone()
            if row:
                return json.loads(row["document"]), False
            if p["status"] not in STOPPED and p["mode"] != self.mode:
                raise Problem(409, "Abra o DevFlow no mesmo modo da auditoria (real ou demonstração) para continuar.")
            p.update(ready=self.clock(), lease="", leased_until=0)
            role = ORDER[p["step"]]
            if self.awaiting_input(p) and (role not in CLARIFYING_ROLES or p["work"]["questions_count"] > 1):
                p["work"]["questions_count"] = max(1, p["work"]["questions_count"])
                self.revise(p, "Retome a etapa usando as decisões registradas e apresente a proposta.",
                            actor="DevFlow")
            elif p["status"] in BUSY or (p["status"] == "failed" and role == "qa"
                                          and p["work"]["failed_stage"] == "contrato"):
                self.queue(p)
            self.event(p, "imported", "DevFlow", "Auditoria importada. As entregas aprovadas foram recuperadas.")
            self.save(db, p)
            return p, True

    def act(self, project_id, action, rev, request_id, note="", target=None):
        request_id = nonce(request_id)
        if not isinstance(note, str) or len(note.strip()) > 1000:
            raise Problem(422, "A mensagem deve ter até 1.000 caracteres.")
        note = note.strip()
        fingerprint = dumps([project_id, action, rev, note, target])
        with self.transaction() as db:
            old = self.replay(db, request_id, fingerprint)
            p = self.read(db, project_id)
            if old:
                return p
            if type(rev) is not int or rev != p["rev"]:
                raise Problem(409, "O projeto mudou. Confira a versão atual e repita a ação.")
            status, work = p["status"], p["work"]
            key = ORDER[min(p["step"], len(ORDER) - 1)]
            if action in {"approve", "approve_with_notes"} and status == "review":
                override = action == "approve_with_notes"
                if not work["review"] or (work["review"]["verdict"] == APPROVAL) == override:
                    raise Problem(409, "O parecer técnico exige ajustes antes do aceite.")
                if override and len(note) < 12:
                    note = DEFAULT_OVERRIDE + (" Observação: " + note if note else "")
                p["approved"][key] = dict(proposal=work["candidate"], review=work["review"],
                                          accepted_at=stamp(self.clock()), note=note)
                if override:
                    p["approved"][key]["approved_with_notes"] = True
                self.event(p, "approved", "Cliente", note or "Entrega aprovada.",
                           {"title": work["candidate"]["title"], "with_notes": override})
                if p["step"] == len(ORDER) - 1:
                    p.update(status="complete", lease="", leased_until=0)
                    self.event(p, "complete", "DevFlow", "Relatório consolidado e liberado.")
                else:
                    p["step"] += 1
                    p["work"] = new_work()
                    self.queue(p)
            elif action == "revise" and status == "review":
                note = input_text(note, "Feedback", 5, 1000)
                if work["revisions"] >= MAX_REVISIONS:
                    raise Problem(409, "Limite de revisões da etapa atingido. Reabra uma etapa aprovada ou cancele.")
                self.event(p, "revision", "Cliente", note)
                self.revise(p, note, actor="Cliente", patch=True)
                work["revisions"] += 1
                work["auto"] = 0
            elif (action == "redo_qa" and key == "qa" and p["jobs"] < MAX_JOBS
                  and (status in {"clarification", "failed"}
                       or (status == "review" and work["review"]["verdict"] == "request_changes"))):
                note = "Refaça o plano de testes com as decisões aprovadas e o parecer registrado."
                self.event(p, "revision", "Cliente", note)
                work["auto"] = 0
                self.revise(p, note, actor="Cliente")
            elif action in {"answer", "continue"} and self.awaiting_input(p):
                if action == "answer":
                    note = input_text(note, "Resposta", 3, 1000)
                    p["inputs"].append({"etapa": key, "perguntas": work["candidate"]["questions"], "resposta": note})
                    self.event(p, "answered", "Cliente", note)
                else:
                    note = "Siga com as informações disponíveis. Registre as lacunas como premissas ou riscos."
                    self.event(p, "continued", "Cliente", note)
                work["questions_count"] = max(1, work["questions_count"])
                self.revise(p, note, actor="Cliente")
            elif (action == "retry" and p["jobs"] < MAX_JOBS
                  and ((status == "failed" and work["failed_stage"] != "esclarecimento")
                       or (status == "review" and work["failed_stage"] in {"parecer", "elaboração"}))):
                self.event(p, "retry", "Cliente", "Nova tentativa solicitada.", {"mensagem": note})
                if status == "review":
                    if work["failed_stage"] == "elaboração":
                        work.update(phase="draft", candidate=None)
                    work["review"] = None
                self.queue(p)
            elif action == "use_draft" and status == "failed" and p["mode"] == self.mode:
                self.event(p, "continued", "Cliente", "Cliente solicitou uma proposta para revisão humana.")
                self.offer_human_review(p, work["error"])
            elif action == "reopen" and status not in BUSY and status != "cancelled":
                note = input_text(note, "Motivo da reabertura", 5, 1000)
                if not isinstance(target, str) or target not in p["approved"] or p["reopens"] >= MAX_REOPENS:
                    raise Problem(409, "Escolha uma etapa aprovada. O limite é de cinco reaberturas.")
                p["step"] = ORDER.index(target)
                superseded = {k: p["approved"].pop(k) for k in ORDER[p["step"]:] if k in p["approved"]}
                self.event(p, "reopened", "Cliente", note, {"versoes_substituidas": list(superseded)})
                p["inputs"].append({"etapa": target, "perguntas": [], "resposta": note})
                p["work"] = new_work()
                p["work"]["previous"] = superseded[target]["proposal"]
                p["work"]["feedback"] = [{"actor": "Cliente", "message": note}]
                p["reopens"] += 1
                self.queue(p)
            elif action == "cancel" and status not in STOPPED:
                p["status"] = "cancelled"
                self.event(p, "cancelled", "Cliente", note or "Projeto cancelado.")
            else:
                raise Problem(409, "A ação não está disponível no estado atual.")
            self.save(db, p)
            db.execute("INSERT INTO requests VALUES(?, ?, ?)", (request_id, project_id, fingerprint))
            return p

    def revise(self, p, note, actor, *, patch=False):
        work = p["work"]
        review = work["review"]
        if actor == "Cliente" and review and review["verdict"] == "request_changes":
            work["feedback"].append({"actor": "Tech Lead", "message": clip(" | ".join(review["findings"]), 1000)})
        work["feedback"].append({"actor": actor, "message": note})
        work.update(phase="draft", previous=work["candidate"] or work["previous"], candidate=None,
                    review=None, patch=patch, partial=None, previous_review=review if patch else None)
        self.queue(p)

    def failure(self, p, message, recoverable=True, stage="inferência", draft=None):
        work = p["work"]
        work["failures"] += 1
        work["error"] = message
        work["failed_stage"] = stage
        p.update(lease="", leased_until=0)
        retry = recoverable and work["failures"] < RETRIES and p["jobs"] < MAX_JOBS
        self.event(p, "failure", "DevFlow", message,
                   {"tentativa": work["failures"], "fase": stage, "nova_tentativa": retry})
        if retry:
            self.queue(p, reset=False, delay=2 ** work["failures"])
        elif recoverable and stage in {"contrato", "conexão", "reserva"}:
            self.offer_human_review(p, message, draft)
        else:
            p["status"] = "failed"

    def offer_human_review(self, p, cause, draft=None):
        work = p["work"]
        key = ORDER[p["step"]]
        if work["phase"] == "review":
            candidate = work["candidate"]
            review = None
            stage, kind = "parecer", "review_unavailable"
            message = "O Tech Lead não entregou um parecer válido. A proposta aguarda revisão humana."
        elif work.get("patch"):
            candidate, review = work["previous"], work.get("previous_review")
            stage, kind = "retrabalho", "patch_unavailable"
            message = "O ajuste não foi aplicado. A proposta anterior foi preservada para sua decisão."
        else:
            candidate, review = preliminary_draft(p, draft), None
            stage, kind = "elaboração", "draft_fallback"
            message = "O DevFlow montou uma proposta preliminar a partir do briefing e dos itens disponíveis."
            self.event(p, "proposal", "DevFlow", candidate["title"], candidate)
        if review is None:
            review = {"verdict": "request_changes", "summary": message,
                      "findings": ["Confira a proposta e os critérios de aceite antes de decidir."]}
        p.update(status="review", lease="", leased_until=0)
        work.update(phase="review", candidate=candidate, review=review, failed_stage=stage,
                    patch=False, partial=None, previous_review=None)
        self.event(p, kind, "DevFlow", message, {"motivo": clip(cause, 490), "agente": ROLES[key][0]})

    def claim(self):
        now = self.clock()
        with self.transaction() as db:
            row = db.execute("SELECT document FROM projects WHERE lease <> '' LIMIT 1").fetchone()
            if row:
                running = json.loads(row["document"])
                if running["leased_until"] > now:
                    return {"job": False}
                if running["status"] == "cancelled":
                    running.update(lease="", leased_until=0)
                else:
                    self.failure(running, "A execução do n8n perdeu a reserva. A fase será retomada.",
                                 stage="reserva")
                self.save(db, running)
            row = db.execute("""
                SELECT document FROM projects WHERE status='queued' AND ready <= ?
                ORDER BY ready, updated, id LIMIT 1
            """, (now,)).fetchone()
            if row is None:
                return {"job": False}
            p = json.loads(row["document"])
            if p["jobs"] >= MAX_JOBS:
                self.failure(p, "Limite global de inferências atingido.", False, "controle")
                self.save(db, p)
                return {"job": False}
            if p["mode"] != self.mode:
                self.failure(p, "O modo atual difere do modo em que este projeto foi iniciado. Restaure o modo anterior.",
                             False, "configuração")
                self.save(db, p)
                return {"job": False}
            p.update(status="running", lease=uuid4().hex, leased_until=now + self.timeout + 120)
            p["jobs"] += 1
            role = ORDER[p["step"]]
            work = p["work"]
            phase = work["phase"]
            completing = phase == "draft" and work.get("partial") is not None
            actor = "Tech Lead" if phase == "review" else ROLES[role][0]
            self.event(p, "running", actor,
                       "Revisão técnica iniciada." if phase == "review" else
                       "Complemento dos itens obrigatórios iniciado." if completing else "Elaboração iniciada.",
                       {"fase": phase, "execucao": p["jobs"]})
            self.save(db, p)
            auth = {"Authorization": f"Bearer {self.token}"} if self.token and self.mode == "live" else {}
            common = {
                "job": True, "project_id": p["id"], "lease": p["lease"],
                "role": "lead" if phase == "review" else role,
                "timeout": self.timeout * 1000, "headers": auth,
            }
            if self.mode == "live" and not self.model:
                return dict(common, role="discover", url=f"{self.base}/v1/models")
            system, user, schema = messages(p)
            editing = phase == "draft" and work.get("patch")
            if phase == "review":
                budget, schema_name, request_phase = 420, "devflow_review", "review"
            elif completing:
                budget, schema_name, request_phase = 800, "devflow_complement", "complement"
            elif editing:
                budget, schema_name, request_phase = 850, "devflow_patch", "patch"
            else:
                budget = 1850 if role == "qa" else 1550
                schema_name, request_phase = "devflow_proposal", "draft"
            if p["work"]["error"].startswith("Resposta interrompida ou incompleta"):
                budget += 450 * p["work"]["failures"]
            headers = dict(auth)
            if self.mode == "demo":
                headers.update({"X-DevFlow-Role": role, "X-DevFlow-Phase": request_phase})
            return dict(common, url=f"{self.base}/v1/chat/completions", headers=headers,
                        payload=dict(model=self.model or "devflow-demo", temperature=0.15,
                                     stream=False, max_tokens=min(self.max_tokens, budget),
                                     messages=[{"role": "system", "content": system},
                                               {"role": "user", "content": user}],
                                     response_format={"type": "json_schema", "json_schema": {
                                         "name": schema_name,
                                         "strict": True, "schema": schema}}))

    def accept_model_list(self, db, p, payload):
        models = payload.get("data") if isinstance(payload, dict) else None
        offered = [m["id"] for m in models if isinstance(m, dict) and isinstance(m.get("id"), str)
                   and "qwen" in m["id"].lower() and "embed" not in m["id"].lower()
                   and "rerank" not in m["id"].lower()] if isinstance(models, list) else []
        values = list(dict.fromkeys(offered))
        if len(values) != 1:
            self.failure(p, "Carregue um Qwen no LM Studio ou defina LM_STUDIO_MODEL com o ID exato retornado por /v1/models.",
                         False, "descoberta de modelo")
        else:
            self.model = values[0]
            self.event(p, "model", "DevFlow", "Qwen detectado no LM Studio.", {"modelo": self.model})
            self.queue(p)
        self.save(db, p)

    def submit(self, result):
        project_id, token = result.get("project_id"), result.get("lease")
        with self.transaction() as db:
            p = self.read(db, project_id)
            if token and p["lease"] == token and p["status"] == "cancelled":
                p.update(lease="", leased_until=0)
                self.save(db, p)
                return {"accepted": False, "reason": "cancelled"}
            if not token or p["status"] != "running" or p["lease"] != token or p["leased_until"] <= self.clock():
                return {"accepted": False, "reason": "stale"}
            status = result.get("status")
            if status != 200:
                message = {
                    400: "LM Studio recusou a solicitação. Confira a janela de contexto e suporte a saída estruturada do Qwen.",
                    401: "LM Studio recusou a autenticação. Verifique LM_STUDIO_TOKEN.",
                    403: "O acesso ao LM Studio foi recusado. Confira a autenticação e o acesso da rede local.",
                    404: "A rota ou o modelo não foi encontrado. Confira a URL e LM_STUDIO_MODEL.",
                    429: "LM Studio está ocupado ou limitou as requisições.",
                    503: "LM Studio está indisponível ou carregando o modelo.",
                }.get(status, "Sem resposta válida do LM Studio. Confira servidor, modelo e tempo limite.")
                self.failure(p, message, status not in {400, 401, 403, 404}, "conexão")
                self.save(db, p)
                return {"accepted": True, "status": p["status"]}
            work = p["work"]
            role = ORDER[p["step"]]
            editing = work["phase"] == "draft" and work.get("patch")
            partial = work.get("partial") if work["phase"] == "draft" else None
            output = None
            try:
                body = result.get("body")
                payload = strict_json(body) if isinstance(body, str) else body
                if result.get("role") == "discover":
                    self.accept_model_list(db, p, payload)
                    return {"accepted": True, "status": p["status"]}
                choice = payload["choices"][0]
                if choice.get("finish_reason") not in (None, "stop"):
                    raise ValueError("Resposta interrompida ou incompleta. Verifique LM_MAX_TOKENS.")
                content = choice["message"]["content"]
                if not isinstance(content, str) or len(content) > 30000:
                    raise ValueError("O modelo precisa retornar um objeto JSON como texto.")
                content = re.sub(r"^\s*<think>.*?</think>\s*", "", content.strip(), flags=re.S)
                if content.startswith("```") and content.endswith("```"):
                    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.I)
                try:
                    output = strict_json(content)
                except json.JSONDecodeError as error:
                    raise ValueError("O texto do modelo não é um objeto JSON válido.") from error
                if editing:
                    output = merge_patch(p, output)
                elif partial is not None:
                    output = complete_draft(role, partial, output)
                elif work["phase"] == "draft":
                    output = unpack_draft(role, output)
                parsed = parse_output(p, output, current=True)
                if work["phase"] == "draft" and parsed["status"] == "needs_input" and not may_clarify(p):
                    raise ValueError("O agente pediu esclarecimentos fora da rodada permitida. "
                                     "Entregue a proposta e registre as lacunas como premissas ou riscos.")
            except MissingTypes as error:
                limit = proposal_limit(role)
                if editing or partial is not None:
                    self.failure(p, str(error), stage="contrato")
                elif len(output["items"]) + len(error.missing) > limit:
                    self.failure(p, f"Reserve espaço para {', '.join(error.missing)}. "
                                 f"Use até {limit} itens no total.", stage="contrato", draft=output)
                else:
                    self.queue(p)
                    work.update(partial=output, error=str(error))
                    self.event(p, "types_missing", "DevFlow", "Itens válidos preservados. "
                               "O próximo pedido vai completar apenas: " + ", ".join(error.missing) + ".",
                               {"tipos": list(error.missing)})
            except MissingCoverage as error:
                if editing:
                    self.failure(p, str(error), stage="contrato")
                else:
                    if partial is not None:
                        self.record_completion(p, missing_types(role, partial))
                    self.complete_qa_coverage(p, output, error.missing)
            except (TypeError, ValueError, KeyError, IndexError, AttributeError) as error:
                reason = str(error) if type(error) is ValueError else "Envelope de resposta inválido no LM Studio."
                if role == "requirements" and partial is not None and missing_types(role, partial) == ("RNF",):
                    repaired = parse_output(p, complete_draft(role, partial, provisional_rnf(partial)), current=True)
                    self.record_completion(p, ("RNF",), reason=reason)
                    self.advance(p, repaired)
                else:
                    self.failure(p, clip(reason, 490), stage="contrato", draft=output)
            else:
                if partial is not None:
                    self.record_completion(p, missing_types(role, partial))
                self.advance(p, parsed)
            self.save(db, p)
            return {"accepted": True, "status": p["status"]}

    def record_completion(self, p, categories, reason=None):
        labels = ", ".join(categories)
        data = {"tipos": list(categories), "origem": "modelo"}
        message = f"Complemento recebido ({labels}). Os itens anteriores foram preservados."
        if reason is not None:
            data.update(origem="preliminar", motivo=clip(reason, 490))
            message = "RNF preliminar incluído a partir de um RF existente. A aplicabilidade depende de revisão e aceite."
        self.event(p, "types_completed", "DevFlow", message, data)

    def complete_qa_coverage(self, p, proposal, missing):
        if len(proposal["items"]) + len(missing) <= proposal_limit("qa"):
            proposal["items"].extend(qa_supplement(p, proposal["items"], missing))
            detail = "A proposta recebeu cenários preliminares para requisitos sem cobertura."
        else:
            proposal = qa_matrix(p)
            detail = "A proposta não cobria os requisitos dentro do limite de itens. Matriz preliminar montada a partir dos critérios aprovados."
        self.event(p, "qa_fallback", "DevFlow", detail, {"requisitos": sorted(missing)})
        self.advance(p, parse_output(p, proposal))

    @staticmethod
    def awaiting_input(p):
        return p["status"] == "clarification" or (
            p["status"] == "failed" and p["work"]["failed_stage"] == "esclarecimento")

    def advance(self, p, data):
        work = p["work"]
        p.update(lease="", leased_until=0)
        work.update(failures=0, error="", failed_stage="", partial=None)
        key = ORDER[p["step"]]
        if work["phase"] == "draft":
            work["candidate"] = data
            if data["status"] == "needs_input":
                work["questions_count"] += 1
                self.event(p, "questions", ROLES[key][0], data["summary"], data)
                p["status"] = "clarification"
            else:
                self.event(p, "proposal", ROLES[key][0], data["title"], data)
                if key == "lead" and not work.get("patch"):
                    work["review"] = {"verdict": APPROVAL, "summary": "Plano inicial do Tech Lead, sujeito à aprovação do cliente.",
                                      "findings": []}
                    p["status"] = "review"
                else:
                    work["phase"] = "review"
                    self.queue(p)
        else:
            work["review"] = data
            work["previous_review"] = None
            self.event(p, "technical_review", "Tech Lead", data["summary"], data)
            p["status"] = "review"

    @staticmethod
    def public(p):
        return {key: value for key, value in p.items() if key not in {"lease", "leased_until", "ready"}}
