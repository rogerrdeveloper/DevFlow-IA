"""Validação do formato de auditoria exportado pelo DevFlow."""

from copy import deepcopy
from datetime import datetime
import re

from agents import MAX_ITEMS, ORDER, MissingTypes, parse_output, proposal_limit

STATES = {"queued", "running", "review", "clarification", "failed", "complete", "cancelled"}


def integer(value, minimum=0, maximum=1_000_000):
    return type(value) is int and minimum <= value <= maximum


def text(value, limit):
    return isinstance(value, str) and len(value) <= limit


def timestamp(value):
    if not text(value, 50):
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def require(condition, message):
    if not condition:
        raise ValueError(message)


def restore(raw, fresh_work):
    require(isinstance(raw, dict), "Use o JSON completo exportado em Auditoria.")
    keys = ("id", "title", "briefing", "mode", "status", "step", "rev", "jobs", "reopens",
            "work", "inputs", "events", "approved", "created_at", "updated_at")
    require(all(key in raw for key in keys), "O JSON está incompleto. Exporte a auditoria no painel antigo.")
    p = deepcopy({key: raw[key] for key in keys})
    require(isinstance(p["id"], str) and re.fullmatch(r"[a-f0-9]{32}", p["id"]),
            "Identificador de projeto inválido.")
    require(text(p["title"], 100) and p["title"].strip() and text(p["briefing"], 5500)
            and len(p["briefing"].strip()) >= 35, "Título ou briefing inválido.")
    require(p["mode"] in ("demo", "live") and isinstance(p["status"], str) and p["status"] in STATES
            and integer(p["step"], maximum=len(ORDER) - 1)
            and all(integer(p[key]) for key in ("rev", "jobs", "reopens"))
            and timestamp(p["created_at"]) and timestamp(p["updated_at"]), "Estado do projeto inválido.")

    active = p["step"]
    approvals = p["approved"]
    work = p["work"]
    expected = ORDER if p["status"] == "complete" else ORDER[:active]
    require(isinstance(approvals, dict) and set(approvals) == set(expected)
            and (p["status"] != "complete" or active == len(ORDER) - 1),
            "As aprovações não correspondem à etapa informada.")
    p["approved"] = {}
    for role in expected:
        record = approvals[role]
        p["step"] = ORDER.index(role)
        require(isinstance(record, dict) and {"proposal", "review", "accepted_at", "note"} <= record.keys()
                and timestamp(record["accepted_at"]) and text(record["note"], 1000),
                "Registro de aprovação inválido.")
        p["work"] = {"phase": "draft"}
        require(parse_output(p, record["proposal"])["status"] == "proposal", "Entrega aprovada inválida.")
        p["work"]["phase"] = "review"
        verdict = parse_output(p, record["review"])["verdict"]
        require(verdict == "recommend_approval" or
                (record.get("approved_with_notes") is True and len(record["note"].strip()) >= 12),
                "Uma entrega aprovada precisa ter parecer favorável ou ressalva registrada.")
        p["approved"][role] = record

    p["step"] = active
    if isinstance(work, dict):
        work.setdefault("patch", False)
        work.setdefault("partial", None)
        work.setdefault("previous_review", None)
    require(isinstance(work, dict) and fresh_work.keys() <= work.keys()
            and isinstance(work["patch"], bool)
            and work["phase"] in ("draft", "review")
            and all(integer(work[k]) for k in ("auto", "revisions", "questions_count", "failures"))
            and text(work["error"], 1000) and text(work["failed_stage"], 60)
            and isinstance(work["feedback"], list), "Metadados da etapa inválidos.")
    require(all(isinstance(entry, dict) and text(entry.get("actor"), 160)
                and text(entry.get("message"), 1000) for entry in work["feedback"]),
            "Feedback da auditoria inválido.")
    require(all(work[key] is None or isinstance(work[key], dict)
                for key in ("candidate", "review", "previous", "previous_review")),
            "Proposta ou parecer inválido.")
    previous = work["previous"]
    require(previous is None or (text(previous.get("summary"), 1150) and isinstance(previous.get("items"), list)
            and all(isinstance(i, dict) and text(i.get("id"), 25) and text(i.get("detail"), 850)
                    for i in previous["items"])), "Versão anterior da etapa inválida.")
    if work["patch"]:
        p["work"] = {"phase": "draft"}
        require(parse_output(p, previous)["status"] == "proposal", "Retrabalho sem uma proposta anterior válida.")

    partial = work["partial"]
    if partial is not None:
        require(work["phase"] == "draft" and not work["patch"] and work["candidate"] is None
                and p["status"] in {"queued", "running", "failed", "cancelled"}, "Complemento fora da etapa de elaboração.")
        p["work"] = {"phase": "draft"}
        try:
            parse_output(p, partial)
        except MissingTypes as omitted:
            require(len(partial["items"]) <= MAX_ITEMS
                    and len(partial["items"]) + len(omitted.missing) <= proposal_limit(ORDER[active]),
                    "Proposta parcial sem espaço para complemento.")
        else:
            raise ValueError("Proposta parcial sem tipos obrigatórios a completar.")

    if p["status"] != "complete":
        p["work"] = {"phase": "draft"}
        candidate = parse_output(p, work["candidate"]) if work["candidate"] is not None else None
        p["work"]["phase"] = "review"
        if work["review"] is not None:
            parse_output(p, work["review"])
        if work["previous_review"] is not None:
            parse_output(p, work["previous_review"])
        if p["status"] == "review":
            require(candidate and candidate["status"] == "proposal" and work["review"],
                    "Uma etapa em aprovação precisa conter proposta e parecer.")
        elif p["status"] == "clarification" or work["failed_stage"] == "esclarecimento":
            require(candidate and candidate["status"] == "needs_input", "As perguntas da etapa estão ausentes.")
        elif work["phase"] == "review":
            require(candidate and candidate["status"] == "proposal", "A proposta em revisão está ausente.")
    p["work"] = {key: work[key] for key in fresh_work}

    require(isinstance(p["inputs"], list) and all(
        isinstance(entry, dict) and entry.get("etapa") in ORDER and text(entry.get("resposta"), 1000)
        and isinstance(entry.get("perguntas"), list)
        and all(text(question, 360) for question in entry["perguntas"]) for entry in p["inputs"]),
        "Respostas do cliente inválidas.")
    require(isinstance(p["events"], list) and bool(p["events"]) and all(
        isinstance(event, dict) and event.get("seq") == index and timestamp(event.get("at"))
        and event.get("step") in ORDER and text(event.get("kind"), 80) and text(event.get("actor"), 160)
        and text(event.get("detail"), 5500) for index, event in enumerate(p["events"], 1)),
        "Histórico inválido ou fora de ordem.")
    return p
