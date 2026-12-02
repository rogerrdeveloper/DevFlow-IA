from concurrent.futures import ThreadPoolExecutor
import json
from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from agents import ORDER, ROLES
from demo import response
from engine import DEFAULT_OVERRIDE, Engine, MAX_JOBS, Problem, local_config
from report import to_html, to_markdown, trace

BRIEF = (ROOT / "examples" / "01-barbearia.txt").read_text(encoding="utf-8").strip()


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = Path(self.directory.name) / "devflow.sqlite"
        self.clock = 1_800_000_000
        self.engine = self.make()

    def make(self, mode="demo", model="", token=""):
        return Engine(self.db, mode, model=model, token=token, timeout=20, clock=lambda: self.clock)

    def create(self, title="Barbearia"):
        return self.engine.create(BRIEF, title, uuid4().hex)

    def submit(self, job, output=None, status=200, raw=None, reason="stop"):
        if raw is None:
            raw = {"choices": [{"finish_reason": reason, "message": {"content": json.dumps(output)}}]}
        return self.engine.submit(dict(project_id=job["project_id"], lease=job["lease"],
                                       role=job["role"], status=status, body=raw))

    def action(self, p, action, note="", target=None, request_id=None):
        return self.engine.act(p["id"], action, p["rev"], request_id or uuid4().hex, note, target)

    def draft(self, role):
        job = self.engine.claim()
        self.assertEqual(job["role"], role)
        self.assertEqual(job["payload"]["response_format"]["type"], "json_schema")
        self.submit(job, response(role, "draft"))

    def reviewer(self, verdict="recommend_approval"):
        job = self.engine.claim()
        self.assertEqual(job["role"], "lead")
        self.assertIn("revisão independente", job["payload"]["messages"][0]["content"])
        review = response("lead", "review")
        review["verdict"] = verdict
        if verdict == "request_changes":
            review["findings"] = ["RF-01: explique o comportamento quando a vaga acabou."]
        self.submit(job, review)

    def initial_approval(self):
        p = self.create()
        self.draft("lead")
        return self.action(self.engine.get(p["id"]), "approve")

    def full_run(self, title="Barbearia"):
        p = self.create(title)
        for step, role in enumerate(ORDER):
            self.draft(role)
            if step:
                self.reviewer()
            p = self.engine.get(p["id"])
            self.assertEqual(p["status"], "review")
            self.assertFalse(self.engine.claim()["job"])
            p = self.action(p, "approve")
        return p

    def advance_to(self, role):
        p = self.create()
        for step, key in enumerate(ORDER[:ORDER.index(role)]):
            self.draft(key)
            if step:
                self.reviewer()
            p = self.action(self.engine.get(p["id"]), "approve")
        return p

    def test_complete_and_report(self):
        p = self.full_run()
        self.assertEqual(p["status"], "complete")
        self.assertEqual(list(p["approved"]), ORDER)
        self.assertEqual(p["jobs"], 17)
        self.assertEqual(len(trace(p)), 4)
        self.assertTrue(all(row[-1].startswith("TESTE-") for row in trace(p)))
        self.assertIn("Matriz de rastreabilidade", to_markdown(p))
        self.assertIn("Imprimir / salvar PDF", to_html(p))

    def test_structured_drafts_have_required_slots_and_complete_all_nine_roles(self):
        p = self.create()
        for index, role in enumerate(ORDER):
            job = self.engine.claim()
            schema = job["payload"]["response_format"]["json_schema"]["schema"]
            slots = schema["properties"]["required_items"]["required"]
            self.assertEqual(tuple(slots), ROLES[role][2])
            proposal = response(role, "draft")
            typed = {}
            additional = []
            for item in proposal["items"]:
                category = item["id"].split("-")[0]
                if category in slots and category not in typed:
                    typed[category] = {k: v for k, v in item.items() if k != "id"}
                else:
                    additional.append({**item, "id": category})
            self.assertEqual(set(typed), set(slots))
            proposal.update(required_items=typed, items=additional)
            self.submit(job, proposal)
            if index:
                self.reviewer()
            pending = self.engine.get(p["id"])
            self.assertEqual(pending["status"], "review", pending["work"]["error"])
            self.assertNotIn(role, pending["approved"])
            self.assertNotIn("required_items", pending["work"]["candidate"])
            p = self.action(pending, "approve")
        self.assertEqual(p["jobs"], 17)
        self.assertEqual(p["status"], "complete")
        self.assertEqual(list(p["approved"]), ORDER)
        self.assertIn("Matriz de rastreabilidade", to_markdown(p))

    def test_a_missing_required_type_keeps_valid_items_and_requests_only_the_complement(self):
        for role, (_, allowed, mandatory, _) in ROLES.items():
            with self.subTest(role=role):
                self.db = Path(self.directory.name) / f"complement-{role}.sqlite"
                self.engine = self.make()
                p = self.advance_to(role)
                category = mandatory[-1]
                initial = response(role, "draft")
                preserved = [i for i in initial["items"] if not i["id"].startswith(category + "-")]
                if not preserved:
                    optional = next(prefix for prefix in allowed if prefix not in mandatory)
                    preserved = [{**initial["items"][0], "id": optional + "-01"}]
                self.submit(self.engine.claim(), {**initial, "items": preserved})
                queued = self.engine.get(p["id"])
                self.assertEqual(queued["status"], "queued")
                self.assertEqual(queued["work"]["partial"]["items"], preserved)
                self.assertEqual(queued["events"][-1]["data"], {"tipos": [category]})
                job = self.engine.claim()
                payload = job["payload"]
                schema = payload["response_format"]["json_schema"]
                self.assertEqual(schema["name"], "devflow_complement")
                self.assertEqual(schema["schema"]["properties"]["required_items"]["required"], [category])
                self.assertEqual(json.loads(payload["messages"][1]["content"])["itens_preservados"], preserved)
                item = next(i for i in initial["items"] if i["id"].startswith(category + "-"))
                self.submit(job, {"required_items": {category: {k: v for k, v in item.items() if k != "id"}}})
                if role != "lead":
                    self.reviewer()
                result = self.engine.get(p["id"])
                self.assertEqual(result["status"], "review")
                self.assertIsNone(result["work"]["partial"])
                self.assertEqual(result["work"]["candidate"]["items"][:len(preserved)], preserved)
                self.assertNotIn(role, result["approved"])

    def test_rnf_fallback_survives_restart_without_dropping_six_functional_requirements(self):
        p = self.initial_approval()
        original = response("requirements", "draft")
        item = original["items"][0]
        original["items"] = [{**item, "id": f"RF-{i:02d}", "title": f"Operação {i}"} for i in range(1, 7)]
        self.submit(self.engine.claim(), original)
        queued = self.engine.get(p["id"])
        restored = Engine(Path(self.directory.name) / "copy.sqlite", mode="demo", clock=lambda: self.clock)
        imported, _ = restored.import_audit(Engine.public(queued))
        self.assertEqual(imported["work"]["partial"], original)
        self.engine = restored
        job = self.engine.claim()
        self.submit(job, original)  # O modelo voltou a omitir o RNF e ignorou o complemento.
        self.reviewer()
        reviewed = self.engine.get(p["id"])
        self.assertEqual(reviewed["status"], "review")
        self.assertEqual(reviewed["approved"], queued["approved"])
        candidate = reviewed["work"]["candidate"]
        self.assertEqual(candidate["items"][:-1], original["items"])
        self.assertEqual(candidate["items"][-1]["id"], "RNF-01")
        self.assertIn("Proposta a validar", candidate["items"][-1]["title"])
        self.assertIn("RF-01", candidate["items"][-1]["acceptance"])
        self.assertEqual([e["data"]["origem"] for e in reviewed["events"] if e["kind"] == "types_completed"],
                         ["preliminar"])
        self.assertEqual(self.action(reviewed, "approve")["step"], ORDER.index("architecture"))
        for role in ORDER[2:]:
            job = self.engine.claim()
            approved = self.engine.get(p["id"])["approved"]
            known_ids = {i["id"] for record in approved.values() for i in record["proposal"]["items"]}
            self.submit(job, response(role, "draft", known_ids))
            self.reviewer()
            result = self.action(self.engine.get(p["id"]), "approve")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(trace(result)), 7)
        self.assertTrue(all(row[-1].startswith("TESTE-") for row in trace(result)))

    def test_retry_legacy_project_paused_for_missing_rnf(self):
        p = self.initial_approval()
        with self.engine.transaction() as db:
            p["status"] = "failed"
            p["work"].pop("partial")
            p["work"].update(failures=3, failed_stage="contrato", error="Tipos obrigatórios ausentes: RNF")
            self.engine.save(db, p)
        self.action(p, "retry")
        proposal = response("requirements", "draft")
        rf = {k: v for k, v in proposal["items"][0].items() if k != "id"}
        blank = dict(title="Qualidade a detalhar", detail="", acceptance="", refs=[])
        self.submit(self.engine.claim(), {**proposal, "items": [], "required_items": {"RF": rf, "RNF": blank}})
        self.assertEqual(self.engine.get(p["id"])["events"][-1]["kind"], "types_missing")
        self.submit(self.engine.claim(), {"required_items": {"RNF": blank}})
        self.reviewer()
        result = self.engine.get(p["id"])
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["approved"], p["approved"])
        self.assertEqual([i["id"] for i in result["work"]["candidate"]["items"]], ["RF-01", "RNF-01"])

    def test_failed_review_can_be_retried_without_regenerating_the_proposal(self):
        p = self.initial_approval()
        self.draft("requirements")
        for _ in range(3):
            self.submit(self.engine.claim(), {"verdict": "inválido"})
            self.clock += 10
        waiting = self.engine.get(p["id"])
        self.assertEqual(waiting["status"], "review")
        self.assertEqual(waiting["work"]["failed_stage"], "parecer")
        self.assertEqual(waiting["work"]["review"]["verdict"], "request_changes")
        self.assertEqual(waiting["events"][-1]["kind"], "review_unavailable")
        self.assertFalse(self.engine.claim()["job"])
        with self.assertRaises(Problem):
            self.action(waiting, "approve")
        self.action(waiting, "retry")
        self.reviewer()
        ready = self.engine.get(p["id"])
        self.assertEqual(ready["work"]["candidate"], waiting["work"]["candidate"])
        self.assertEqual(self.action(ready, "approve")["step"], ORDER.index("architecture"))

    def test_no_approval_before_result(self):
        p = self.create()
        with self.assertRaisesRegex(Problem, "ação não está disponível"):
            self.action(p, "approve")
        self.draft("lead")
        self.assertEqual(self.engine.get(p["id"])["step"], 0)
        self.assertFalse(self.engine.claim()["job"])

    def test_optimistic_concurrency_and_request_replay(self):
        p = self.create()
        self.draft("lead")
        p = self.engine.get(p["id"])
        nonce = uuid4().hex
        first = self.action(p, "approve", request_id=nonce)
        second = self.action(p, "approve", request_id=nonce)
        self.assertEqual(first, second)
        with self.assertRaises(Problem) as raised:
            self.action(p, "approve")
        self.assertEqual(raised.exception.status, 409)

    def test_creation_request_id(self):
        nonce = uuid4().hex
        a = self.engine.create(BRIEF, "Um", nonce)
        b = self.engine.create(BRIEF, "Um", nonce)
        self.assertEqual(a["id"], b["id"])
        with self.assertRaisesRegex(Problem, "mesmo identificador"):
            self.engine.create(BRIEF, "Dois", nonce)

    def test_rework_requires_authorization_and_applies_only_the_requested_fields(self):
        p = self.initial_approval()
        self.draft("requirements")
        self.reviewer("request_changes")
        p = self.engine.get(p["id"])
        self.assertEqual(p["status"], "review")
        self.assertFalse(self.engine.claim()["job"])
        with self.assertRaisesRegex(Problem, "parecer técnico"):
            self.action(p, "approve")
        original = p["work"]["candidate"]
        self.action(p, "revise", "Registrar o que ocorre no horário indisponível.")
        job = self.engine.claim()
        data = json.loads(job["payload"]["messages"][1]["content"])
        self.assertIn("horário indisponível", json.dumps(data["feedback_desta_etapa"], ensure_ascii=False))
        self.assertEqual([i["id"] for i in data["itens_editaveis"]], ["RF-01"])
        self.assertEqual(job["payload"]["max_tokens"], 850)
        self.submit(job, {"edits": [{"id": "RF-02", "field": "detail", "value": "Fora do escopo."}],
                          "additions": [], "removals": []})
        self.assertIn("fora dos itens", self.engine.get(p["id"])["work"]["error"])
        self.clock += 10
        expected = "Se a vaga estiver ocupada, a tela informa o conflito e oferece alternativas."
        self.submit(self.engine.claim(), {"edits": [{"id": "RF-01", "field": "acceptance", "value": expected}],
                                         "additions": [], "removals": []})
        pending = self.engine.get(p["id"])
        self.assertEqual(pending["work"]["candidate"],
                         {**original, "items": [{**original["items"][0], "acceptance": expected},
                                                  *original["items"][1:]]})
        target = Engine(Path(self.directory.name) / "patch.sqlite", mode="demo", clock=lambda: self.clock)
        target.import_audit(Engine.public(pending))
        self.engine = target
        review_job = self.engine.claim()
        self.assertEqual(review_job["payload"]["max_tokens"], 420)
        review_data = json.loads(review_job["payload"]["messages"][1]["content"])
        self.assertEqual(len(review_data["ajustes_em_revisao"]["itens_alterados"]), 1)
        self.assertNotIn("proposta_a_revisar", review_data)
        self.submit(review_job, response("lead", "review"))
        self.assertEqual(self.action(target.get(p["id"]), "approve")["step"], 2)

    def test_pm_ids_are_assigned_without_retry_and_preserved_in_approval(self):
        p = self.advance_to("pm")
        job = self.engine.claim()
        proposal = response("pm", "draft")
        kind = job["payload"]["response_format"]["json_schema"]["schema"]
        self.assertEqual(kind["properties"]["items"]["items"]["properties"]["id"]["enum"], ["MARCO", "TAREFA", "RISCO"])
        proposal["items"][1]["id"] = "MARCO-01"
        proposal["items"][2]["id"] = " risco_1 "
        proposal["items"].append({**proposal["items"][0], "id": "MARCO-02"})
        self.submit(job, proposal)
        stored = self.engine.get(p["id"])
        self.assertEqual(stored["work"]["phase"], "review")
        self.assertEqual([i["id"] for i in stored["work"]["candidate"]["items"]],
                         ["MARCO-01", "MARCO-03", "RISCO-01", "MARCO-02"])
        self.reviewer()
        accepted = self.action(self.engine.get(p["id"]), "approve")
        self.assertEqual(list(accepted["approved"])[-1], "pm")
        self.assertEqual(self.engine.claim()["role"], "writer")

    def test_truncated_response_increases_the_token_budget_on_retry(self):
        p = self.create()
        job = self.engine.claim()
        self.assertEqual(job["payload"]["max_tokens"], 1550)
        self.submit(job, raw={"choices": [{"finish_reason": "length"}]})
        self.clock += 10
        self.assertIn("incompleta", self.engine.get(p["id"])["work"]["error"])
        job = self.engine.claim()
        self.assertEqual(job["payload"]["max_tokens"], 2000)
        self.submit(job, response("lead", "draft"))
        self.assertEqual(self.engine.get(p["id"])["status"], "review")

    def test_ux_abbreviated_item_ids_and_new_links_resolve_to_existing_artifacts(self):
        p = self.advance_to("ux")
        with self.engine.transaction() as db:
            p["status"] = "failed"
            p["work"].pop("previous_review")
            p["work"].update(failures=3, failed_stage="contrato", error="ID inválido ou repetido: TEL-01.")
            self.engine.save(db, p)
        self.action(p, "retry")
        proposal = response("ux", "draft")
        screen = next(i for i in proposal["items"] if i["id"] == "TELA-01")
        screen["id"] = "TEL-01"
        original = deepcopy(proposal)
        self.submit(self.engine.claim(), proposal)
        queued = self.engine.get(p["id"])
        items = queued["work"]["candidate"]["items"]
        self.assertEqual(items, [{**item, "id": "TELA-01"} if item["id"] == "TEL-01" else item
                                 for item in original["items"]])
        self.assertEqual(queued["work"]["failures"], 0)
        self.reviewer()
        p = self.action(self.engine.get(p["id"]), "approve")
        downstream = response("business", "draft")
        downstream["items"][0]["refs"].append("tel_1")
        self.submit(self.engine.claim(), downstream)
        self.assertIn("TELA-01", self.engine.get(p["id"])["work"]["candidate"]["items"][0]["refs"])

    def test_authorized_single_field_edits_preserve_all_other_content_in_each_role(self):
        for role in ORDER:
            with self.subTest(role=role):
                self.db = Path(self.directory.name) / f"patch-{role}.sqlite"
                self.engine = self.make()
                p = self.advance_to(role)
                self.draft(role)
                pending = self.engine.get(p["id"])
                proposal = pending["work"]["candidate"]
                item_id = proposal["items"][0]["id"]
                if role != "lead":
                    finding = {"verdict": "request_changes", "summary": "Ajuste solicitado.",
                               "findings": [f"{item_id}: ajuste o título para destacar o objetivo."]}
                    self.submit(self.engine.claim(), finding)
                    pending = self.engine.get(p["id"])
                note = f"{item_id}: ajustar somente o título."
                self.action(pending, "revise", note)
                job = self.engine.claim()
                edit_schema = job["payload"]["response_format"]["json_schema"]["schema"]["properties"]["edits"]["items"]
                self.assertEqual(edit_schema["properties"]["id"]["enum"], ["proposta", item_id])
                new_title = "Objetivo em revisão"
                self.submit(job, {"edits": [{"id": item_id, "field": "title", "value": new_title}],
                                  "additions": [], "removals": []})
                expected = deepcopy(proposal)
                expected["items"][0]["title"] = new_title
                updated = self.engine.get(p["id"])
                self.assertEqual(updated["work"]["candidate"], expected)
                self.assertEqual(updated["approved"], pending["approved"])
                self.reviewer()
                self.assertEqual(self.engine.get(p["id"])["status"], "review")

    def test_failed_patch_restores_previous_proposal_and_verdict_even_after_restart(self):
        p = self.advance_to("ux")
        self.draft("ux")
        finding = {"verdict": "request_changes", "summary": "Falta confirmar a mensagem de erro.",
                   "findings": ["TEL-01: confira a mensagem após o conflito."]}
        self.submit(self.engine.claim(), finding)
        initial = self.engine.get(p["id"])
        self.action(initial, "revise", "Aplique apenas a correção do parecer.")
        restarted = self.make()
        self.engine = restarted
        for _ in range(3):
            job = self.engine.claim()
            target = job["payload"]["response_format"]["json_schema"]["schema"]["properties"]["edits"]["items"]
            self.assertEqual(target["properties"]["id"]["enum"], ["proposta", "TELA-01"])
            self.submit(job, {"edits": [{"id": "JORNADA-01", "field": "title", "value": "Mudança fora do escopo"}],
                              "additions": [], "removals": []})
            self.clock += 10
        waiting = self.engine.get(p["id"])
        self.assertEqual(waiting["status"], "review")
        self.assertEqual(waiting["events"][-1]["kind"], "patch_unavailable")
        self.assertEqual(waiting["work"]["candidate"], initial["work"]["candidate"])
        self.assertEqual(waiting["work"]["review"], finding)
        self.assertFalse(self.engine.claim()["job"])
        advanced = self.action(waiting, "approve_with_notes")
        self.assertEqual(advanced["approved"]["ux"]["review"], finding)
        self.assertEqual(advanced["step"], ORDER.index("business"))
        context = json.loads(self.engine.claim()["payload"]["messages"][1]["content"])
        ux = context["dependencias_aprovadas"]["ux"]
        self.assertEqual(ux["ressalva_do_cliente"], DEFAULT_OVERRIDE)
        self.assertEqual(ux["pendencias_do_parecer"], finding["findings"])

    def test_every_role_can_deliver_and_reach_the_report_after_repeated_bad_model_responses(self):
        p = self.create()
        for index, role in enumerate(ORDER):
            for _ in range(3):
                job = self.engine.claim()
                self.assertEqual(job["role"], role)
                self.submit(job, raw={"choices": [{"message": {"content": "{incompleto"}}]})
                self.clock += 10
            ready = self.engine.get(p["id"])
            self.assertEqual(ready["status"], "review")
            self.assertTrue(ready["work"]["candidate"]["items"])
            self.assertEqual(ready["events"][-1]["kind"], "draft_fallback")
            self.assertNotIn(role, ready["approved"])
            self.assertFalse(self.engine.claim()["job"])
            self.assertEqual(ready["step"], index)
            p = self.action(ready, "approve_with_notes")
        self.assertEqual(p["jobs"], 27)
        self.assertEqual(p["status"], "complete")
        self.assertEqual(len(p["approved"]), 9)
        self.assertTrue(all(row[-1].startswith("TESTE-") for row in trace(p)))
        self.assertIn("Aprovação humana com ressalva", to_markdown(p))
        copy = Engine(Path(self.directory.name) / "fallback-audit.sqlite", mode="demo", clock=lambda: self.clock)
        self.assertEqual(copy.import_audit(Engine.public(p))[0]["status"], "complete")

    def test_preliminary_draft_keeps_valid_item_when_another_cannot_be_classified(self):
        p = self.advance_to("ux")
        draft = response("ux", "draft")
        accepted_item = deepcopy(draft["items"][0])
        draft["items"][1]["id"] = "INDEFINIDO-01"
        for _ in range(3):
            self.submit(self.engine.claim(), deepcopy(draft))
            self.clock += 10
        ready = self.engine.get(p["id"])
        self.assertEqual(ready["status"], "review")
        self.assertEqual(ready["work"]["candidate"]["items"], [accepted_item])
        self.assertIn("INDEFINIDO-01", ready["events"][-1]["data"]["motivo"])

    def test_clarification_and_context(self):
        p = self.create()
        job = self.engine.claim()
        proposal = response("lead", "draft")
        proposal.update(status="needs_input", questions=["Qual prazo define o MVP?"], items=[])
        proposal["required_items"] = {"PLANO": dict(title="", detail="", acceptance="", refs=[])}
        self.submit(job, proposal)
        p = self.engine.get(p["id"])
        self.assertEqual(p["status"], "clarification")
        self.assertFalse(self.engine.claim()["job"])
        p = self.action(p, "answer", "Não há prazo fixado.")
        job = self.engine.claim()
        self.assertIn("Não há prazo", job["payload"]["messages"][1]["content"])
        self.submit(job, response("lead", "draft"))

    def test_escalates_repeated_clarifications(self):
        p = self.create()
        proposal = response("lead", "draft")
        proposal.update(status="needs_input", questions=["Qual decisão falta?"], items=[])
        self.submit(self.engine.claim(), proposal)
        p = self.action(self.engine.get(p["id"]), "answer", "Pode seguir com o que já foi definido.")
        for _ in range(3):
            job = self.engine.claim()
            schema = job["payload"]["response_format"]["json_schema"]["schema"]
            self.assertEqual(schema["properties"]["status"]["enum"], ["proposal"])
            self.submit(job, proposal)
            self.clock += 10
        p = self.engine.get(p["id"])
        self.assertEqual(p["status"], "review")
        self.assertEqual(p["work"]["failed_stage"], "elaboração")
        self.assertEqual(sum(event["kind"] == "questions" for event in p["events"]), 1)
        self.action(p, "retry")
        self.draft("lead")

    def test_three_invalid_responses_then_retry(self):
        p = self.create()
        for _ in range(3):
            self.submit(self.engine.claim(), raw={"choices": [{"message": {"content": "{nao-json}"}}]})
            self.clock += 8
        p = self.engine.get(p["id"])
        self.assertEqual(p["status"], "review")
        self.assertEqual(p["work"]["failures"], 3)
        self.action(p, "retry")
        self.draft("lead")
        self.assertEqual(self.engine.get(p["id"])["status"], "review")

    def test_partial_model_output_is_not_consumed(self):
        p = self.create()
        self.submit(self.engine.claim(), response("lead", "draft"), reason="length")
        self.assertIn("LM_MAX_TOKENS", self.engine.get(p["id"])["work"]["error"])

    def test_code_and_unknown_requirements_are_rejected(self):
        p = self.initial_approval()
        proposal = response("requirements", "draft")
        proposal["items"][0]["refs"].append("RF-99")
        self.submit(self.engine.claim(), proposal)
        self.assertIn("IDs sem aprovação", self.engine.get(p["id"])["work"]["error"])
        self.clock += 8
        proposal = response("requirements", "draft")
        proposal["items"][0]["detail"] = "CREATE TABLE Agenda"
        self.submit(self.engine.claim(), proposal)
        self.assertIn("linguagem natural", self.engine.get(p["id"])["work"]["error"])

    def test_missing_qa_coverage(self):
        p = self.advance_to("qa")
        proposal = response("qa", "draft")
        proposal["items"] = proposal["items"][:1]
        self.submit(self.engine.claim(), proposal)
        p = self.engine.get(p["id"])
        self.assertEqual(p["work"]["phase"], "review")
        self.assertEqual(p["work"]["candidate"]["items"][0]["id"], "TESTE-01")
        self.assertEqual(p["events"][-2]["data"]["requisitos"], ["RF-02", "RNF-02"])
        self.reviewer()
        self.assertNotIn("qa", self.engine.get(p["id"])["approved"])

    def test_qa_keeps_all_valid_cases_when_complement_extends_beyond_eight_items(self):
        p = self.advance_to("qa")
        proposal = response("qa", "draft")
        lower = proposal["items"][0]
        proposal["items"] = [{**lower, "id": f"TESTE-{n:02d}", "refs": ["RF-01"]} for n in range(1, 7)]
        saved_cases = deepcopy(proposal["items"])
        self.submit(self.engine.claim(), proposal)
        queued = self.engine.get(p["id"])
        candidate = queued["work"]["candidate"]["items"]
        self.assertEqual(candidate[:6], saved_cases)
        self.assertEqual(len(candidate), 9)
        self.assertEqual({ref for i in candidate for ref in i["refs"]}, {"RF-01", "RF-02", "RNF-01", "RNF-02"})

    def test_qa_question_loop_uses_approved_criteria_and_advances_after_acceptance(self):
        p = self.advance_to("qa")
        proposal = response("qa", "draft")
        proposal.update(status="needs_input", questions=["Quantas falhas de serviço devo simular?"], items=[])
        for attempt in range(3):
            job = self.engine.claim()
            system, context = job["payload"]["messages"]
            self.assertIn("não bloqueiam o plano", system["content"])
            self.assertIn("ids_obrigatorios_em_refs_dos_testes", json.loads(context["content"]))
            self.submit(job, proposal)
            p = self.engine.get(p["id"])
            if attempt < 2:
                self.assertEqual(p["status"], "queued")
                self.assertEqual(p["work"]["phase"], "draft")
            self.clock += 10
        self.assertEqual(p["work"]["phase"], "review")
        self.assertEqual(p["events"][-1]["kind"], "draft_fallback")
        for requirement, case in zip(p["approved"]["requirements"]["proposal"]["items"], p["work"]["candidate"]["items"]):
            self.assertEqual(case["refs"], [requirement["id"]])
            self.assertIn("Dado ", case["detail"])
            self.assertIn("\nQuando ", case["detail"])
            self.assertTrue(case["acceptance"].startswith("Então "))
        self.assertIn("a tela exibe seu estado.", p["work"]["candidate"]["items"][0]["acceptance"])
        self.assertEqual(self.action(p, "approve_with_notes")["step"], ORDER.index("pm"))

    def test_qa_rejects_cases_with_coverage_but_no_concrete_steps(self):
        p = self.advance_to("qa")
        proposal = response("qa", "draft")
        proposal["items"][0]["detail"] = "Testar a concorrência."
        self.submit(self.engine.claim(), proposal)
        p = self.engine.get(p["id"])
        self.assertEqual(p["work"]["phase"], "draft")
        self.assertIn("TESTE-01: descreva Dado e Quando", p["work"]["error"])

    def test_qa_unusable_review_waits_for_human_instead_of_redrafting(self):
        p = self.advance_to("qa")
        self.draft("qa")
        invalid = dict(verdict="request_changes", summary="Precisamos refazer.",
                       findings=["Pergunte quantos clientes de teste usar."])
        for _ in range(3):
            job = self.engine.claim()
            self.assertEqual(job["role"], "lead")
            self.submit(job, invalid)
            self.clock += 10
        p = self.engine.get(p["id"])
        self.assertEqual(p["status"], "review")
        self.assertEqual(p["events"][-1]["actor"], "DevFlow")
        self.assertIn("revisão humana", p["work"]["review"]["summary"])
        self.assertFalse(self.engine.claim()["job"])
        self.assertNotIn("qa", p["approved"])
        with self.assertRaises(Problem):
            self.action(p, "approve")

    def test_redo_qa_resumes_a_legacy_audit_without_losing_decisions(self):
        p = self.advance_to("qa")
        approvals = p["approved"]
        self.draft("qa")
        self.reviewer("request_changes")
        p = self.engine.get(p["id"])
        p["work"]["revisions"] = 6
        p["work"]["candidate"]["items"][0]["detail"] = "Caso genérico de uma versão anterior."
        target = Engine(Path(self.directory.name) / "old_review.sqlite", mode="demo", clock=lambda: self.clock)
        stored, imported = target.import_audit(Engine.public(p))
        self.assertTrue(imported)
        self.engine = target
        request = uuid4().hex
        resumed = self.action(stored, "redo_qa", request_id=request)
        self.assertEqual(resumed, self.action(stored, "redo_qa", request_id=request))
        self.assertEqual(resumed["approved"], approvals)
        self.assertEqual(resumed["events"][:-1], stored["events"])
        self.assertEqual(resumed["work"]["previous"], stored["work"]["candidate"])
        job = target.claim()
        self.assertEqual(job["role"], "qa")
        context = json.loads(job["payload"]["messages"][1]["content"])
        self.assertEqual(context["versao_anterior"]["items"], stored["work"]["candidate"]["items"])
        self.assertIn("RF-01", context["feedback_desta_etapa"][-2]["message"])
        self.submit(job, response("qa", "draft"))
        self.reviewer()
        self.assertEqual(self.action(target.get(p["id"]), "approve")["step"], ORDER.index("pm"))

    def test_pm_and_writer_do_not_ask_for_operational_details(self):
        p = self.advance_to("pm")
        for role in ("pm", "writer"):
            job = self.engine.claim()
            schema = job["payload"]["response_format"]["json_schema"]["schema"]
            self.assertEqual(schema["properties"]["status"]["enum"], ["proposal"])
            self.submit(job, response(role, "draft"))
            self.reviewer()
            p = self.action(self.engine.get(p["id"]), "approve")
        self.assertEqual(p["status"], "complete")

    def test_import_legacy_qa_preserves_work_and_is_idempotent(self):
        p = self.advance_to("qa")
        legacy = response("qa", "draft")
        legacy.update(status="needs_input", questions=["Como priorizar os horários?"], items=[])
        p["work"].update(candidate=legacy, questions_count=4, failed_stage="esclarecimento")
        p["status"] = "failed"
        p["inputs"].append({"etapa": "qa", "perguntas": legacy["questions"], "resposta": "Em ordem cronológica."})
        initial = Engine.public(p)
        target = Engine(Path(self.directory.name) / "restored.sqlite", mode="demo", clock=lambda: self.clock)
        stored, imported = target.import_audit(initial)
        self.assertTrue(imported)
        self.assertEqual(stored["status"], "queued")
        self.assertEqual(stored["approved"], p["approved"])
        self.assertEqual(stored["inputs"], p["inputs"])
        self.assertEqual(stored["events"][:-1], p["events"])
        self.assertEqual(stored["id"], p["id"])
        self.assertEqual(target.claim()["role"], "qa")
        again, imported = target.import_audit(initial)
        self.assertFalse(imported)
        self.assertEqual(again["status"], "running")

    def test_import_keeps_pending_approval_and_rejects_incomplete_audit(self):
        p = self.create()
        self.draft("lead")
        snapshot = Engine.public(self.engine.get(p["id"]))
        target = Engine(Path(self.directory.name) / "restore.sqlite", mode="demo", clock=lambda: self.clock)
        with self.assertRaisesRegex(Problem, "incompleto"):
            target.import_audit({"events": snapshot["events"]})
        imported, _ = target.import_audit(snapshot)
        self.assertEqual(imported["status"], "review")
        self.assertFalse(target.claim()["job"])

    def test_legacy_qa_can_resume_from_existing_database(self):
        p = self.advance_to("qa")
        legacy = response("qa", "draft")
        legacy.update(status="needs_input", questions=["Quantas falhas devo simular?"], items=[])
        with self.engine.transaction() as db:
            p["work"].update(candidate=legacy, questions_count=3)
            p["status"] = "clarification"
            self.engine.save(db, p)
        legacy_project = self.engine.get(p["id"])
        resumed = self.action(legacy_project, "continue")
        self.assertEqual(resumed["status"], "queued")
        self.assertEqual(resumed["approved"], legacy_project["approved"])
        self.draft("qa")

    def test_human_override_preserves_technical_verdict(self):
        p = self.advance_to("qa")
        self.draft("qa")
        self.reviewer("request_changes")
        p = self.engine.get(p["id"])
        p = self.action(p, "approve_with_notes")
        self.assertEqual(p["step"], ORDER.index("pm"))
        self.assertTrue(p["approved"]["qa"]["approved_with_notes"])
        self.assertEqual(p["approved"]["qa"]["note"], DEFAULT_OVERRIDE)
        self.assertEqual(p["approved"]["qa"]["review"]["verdict"], "request_changes")
        target = Engine(Path(self.directory.name) / "override.sqlite", mode="demo", clock=lambda: self.clock)
        restored, _ = target.import_audit(Engine.public(p))
        self.assertTrue(restored["approved"]["qa"]["approved_with_notes"])

    def test_pauses_immediately_for_invalid_credentials(self):
        p = self.create()
        self.submit(self.engine.claim(), status=401)
        p = self.engine.get(p["id"])
        self.assertEqual(p["status"], "failed")
        self.assertIn("LM_STUDIO_TOKEN", p["work"]["error"])

    def test_can_choose_a_preliminary_proposal_when_provider_configuration_blocks_the_stage(self):
        p = self.initial_approval()
        self.submit(self.engine.claim(), status=401)
        blocked = self.engine.get(p["id"])
        ready = self.action(blocked, "use_draft")
        self.assertEqual(ready["status"], "review")
        self.assertFalse(self.engine.claim()["job"])
        self.assertEqual(ready["approved"], blocked["approved"])
        self.assertEqual([item["id"] for item in ready["work"]["candidate"]["items"]], ["RF-01", "RNF-01"])
        self.assertEqual(self.action(ready, "approve_with_notes")["step"], ORDER.index("architecture"))

    def test_connection_failure_during_complement_keeps_the_partial_proposal(self):
        p = self.initial_approval()
        response_without_rnf = response("requirements", "draft")
        response_without_rnf["items"] = [i for i in response_without_rnf["items"] if i["id"].startswith("RF-")]
        self.submit(self.engine.claim(), response_without_rnf)
        complement = self.engine.claim()
        self.submit(complement, status=503)
        waiting = self.engine.get(p["id"])
        self.assertEqual(waiting["status"], "queued")
        self.assertEqual(waiting["work"]["partial"], response_without_rnf)
        self.assertFalse(self.engine.claim()["job"])
        self.clock += 10
        complement = self.engine.claim()
        item = next(i for i in response("requirements", "draft")["items"] if i["id"].startswith("RNF-"))
        self.submit(complement, {"required_items": {"RNF": {k: v for k, v in item.items() if k != "id"}}})
        self.reviewer()
        ready = self.engine.get(p["id"])
        self.assertEqual(ready["status"], "review")
        self.assertEqual(ready["work"]["candidate"]["items"][:-1], response_without_rnf["items"])

    def test_recovery_after_restart_and_duplicate_callback(self):
        p = self.create()
        first_job = self.engine.claim()
        self.engine = self.make()
        self.assertFalse(self.engine.claim()["job"])
        self.clock += 150
        self.assertFalse(self.engine.claim()["job"])
        self.clock += 4
        second_job = self.engine.claim()
        self.assertNotEqual(first_job["lease"], second_job["lease"])
        self.assertFalse(self.submit(first_job, response("lead", "draft"))["accepted"])
        self.assertTrue(self.submit(second_job, response("lead", "draft"))["accepted"])
        self.assertFalse(self.submit(second_job, response("lead", "draft"))["accepted"])
        self.assertEqual(self.engine.get(p["id"])["status"], "review")

    def test_claim_concurrency(self):
        self.create("Um")
        self.create("Dois")
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: self.engine.claim(), range(8)))
        self.assertEqual(sum(result["job"] for result in results), 1)

    def test_panel_reads_during_uncommitted_write(self):
        p = self.create()
        with self.engine.transaction() as writer:
            writer.execute("UPDATE projects SET document = ? WHERE id = ?", ('{"title":"Novo"}', p["id"]))
            self.assertEqual(self.engine.get(p["id"])["title"], p["title"])
            self.assertEqual(self.engine.projects()[0]["id"], p["id"])

    def test_late_callback_after_cancellation(self):
        p = self.create()
        first = self.engine.claim()
        other = self.create("Segundo projeto")
        p = self.action(self.engine.get(p["id"]), "cancel")
        self.assertEqual(p["status"], "cancelled")
        self.assertFalse(self.engine.claim()["job"])
        self.assertEqual(self.submit(first, response("lead", "draft"))["reason"], "cancelled")
        self.assertEqual(self.engine.claim()["project_id"], other["id"])

    def test_reopen_supersedes_downstream_and_blocks_report(self):
        p = self.full_run()
        p = self.action(p, "reopen", "Novo perfil de aprovação.", "requirements")
        self.assertEqual(p["step"], 1)
        self.assertEqual(list(p["approved"]), ["lead"])
        self.assertEqual(p["status"], "queued")
        self.assertEqual(len(p["events"][-1]["data"]["versoes_substituidas"]), 8)
        job = self.engine.claim()
        self.assertIn("Novo perfil", job["payload"]["messages"][1]["content"])

    def test_live_discovery_and_auth(self):
        self.engine = self.make("live", token="example-token")
        self.create()
        discovery = self.engine.claim()
        self.assertEqual(discovery["role"], "discover")
        self.assertTrue(discovery["url"].endswith("/v1/models"))
        self.assertEqual(discovery["headers"]["Authorization"], "Bearer example-token")
        self.submit(discovery, raw={"data": [{"id": "qwen/qwen3-vl-4b-instruct"}, {"id": "embedding"}]})
        job = self.engine.claim()
        self.assertEqual(job["payload"]["model"], "qwen/qwen3-vl-4b-instruct")
        self.assertEqual(job["payload"]["stream"], False)
        self.assertTrue(job["url"].endswith("/v1/chat/completions"))

    def test_ambiguous_model_pauses(self):
        self.engine = self.make("live")
        p = self.create()
        self.submit(self.engine.claim(), raw={"data": [{"id": "qwen-a"}, {"id": "qwen-b"}]})
        p = self.engine.get(p["id"])
        self.assertEqual(p["status"], "failed")
        self.assertIn("LM_STUDIO_MODEL", p["work"]["error"])

    def test_mode_switch_preserves_original_project(self):
        p = self.create()
        self.engine = self.make("live", model="qwen")
        self.assertFalse(self.engine.claim()["job"])
        self.assertEqual(self.engine.get(p["id"])["status"], "failed")
        self.engine = self.make("demo")
        self.action(self.engine.get(p["id"]), "retry")
        self.draft("lead")

    def test_global_limit_prevents_remaining_queue_from_looping(self):
        p = self.create()
        with self.engine.transaction() as db:
            p["jobs"] = MAX_JOBS
            self.engine.save(db, p)
        self.assertFalse(self.engine.claim()["job"])
        self.assertIn("Limite global", self.engine.get(p["id"])["work"]["error"])

    def test_html_escapes_injected_briefing_labels(self):
        p = self.full_run("<script>alert('demo')</script>")
        html = to_html(p)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;script&gt;", to_markdown(p))

    def test_native_defaults_use_loopback_and_project_directory(self):
        root = Path(self.directory.name)
        with patch("engine.PROJECT_ROOT", root), patch.dict(os.environ, {}, clear=True):
            native = Engine.from_env()
        self.assertEqual(native.db, str(root / ".devflow" / "devflow.sqlite"))
        self.assertEqual(native.base, "http://127.0.0.1:1234")

    def test_windows_env_and_demo_override(self):
        root = Path(self.directory.name)
        (root / ".env").write_text(
            '\ufeff# Configuração local\r\n LM_STUDIO_URL=http://127.0.0.1:4321/v1\r\n'
            'LM_STUDIO_MODEL="qwen/qwen3-vl"\r\nDEVFLOW_DB=.devflow/alternativo.sqlite\r\n',
            encoding="utf-8",
        )
        with patch("engine.PROJECT_ROOT", root), patch.dict(os.environ, {}, clear=True):
            live = Engine.from_env()
            demo = Engine.from_env("demo")
        self.assertEqual(live.base, "http://127.0.0.1:4321")
        self.assertEqual(live.model, "qwen/qwen3-vl")
        self.assertEqual(demo.base, "http://127.0.0.1:8788")
        self.assertEqual(demo.db, str(root / ".devflow" / "alternativo.sqlite"))

    def test_environment_parse_failure_identifies_the_line(self):
        path = Path(self.directory.name) / ".env"
        path.write_text("# Configuração\nmodelo invalido\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "linha 2"):
            local_config(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
