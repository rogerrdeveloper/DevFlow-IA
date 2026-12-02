// Executa as expressões e a topologia exportadas contra a API local.
// Valida o contrato dos nós independentemente do runtime n8n.
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import { randomUUID } from "node:crypto";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";

const config = JSON.parse(await readFile(new URL("../n8n/DevFlow_AI.json", import.meta.url), "utf-8"));
const nodes = new Map(config.nodes.map((node) => [node.name, node]));
const history = new Map();
const worker = process.env.DEVFLOW_TEST_WORKER || "http://127.0.0.1:8788";
const dashboard = process.env.DEVFLOW_TEST_PANEL || "http://127.0.0.1:8787";

function evaluate(value, data) {
  if (typeof value !== "string" || !value.startsWith("={{")) return value;
  const expression = value.slice(3, -2);
  return Function("$json", "$", `return (${expression});`)(data, (name) => ({
    first: () => ({ json: history.get(name) }),
  }));
}

export async function runNode(name, data, transform) {
  const node = nodes.get(name);
  assert.ok(node, name);
  const params = node.parameters;
  let result = data;
  let output = 0;
  if (node.type.endsWith(".httpRequest")) {
    const url = evaluate(params.url, data).replace("http://127.0.0.1:8788", worker);
    const headers = params.sendHeaders ? JSON.parse(evaluate(params.jsonHeaders, data)) : {};
    if (params.sendBody) headers["Content-Type"] = "application/json";
    const response = await fetch(url, {
      method: params.method,
      headers,
      body: params.sendBody ? evaluate(params.jsonBody, data) : undefined,
    });
    const responseOptions = params.options.response?.response;
    if (responseOptions?.fullResponse) {
      const field = responseOptions.responseFormat === "text"
        ? responseOptions.outputPropertyName ?? "data"
        : "body";
      let content = responseOptions.responseFormat === "text"
        ? await response.text()
        : await response.json();
      if (transform) content = transform(name, content);
      result = { statusCode: response.status, [field]: content };
    } else {
      assert.equal(response.ok, true, `${name} retornou ${response.status}`);
      result = await response.json();
    }
  } else if (node.type.endsWith(".code")) {
    const items = Function("$input", params.jsCode)({ all: () => [{ json: data }] });
    if (!items.length) return result;
    result = items[0].json;
  } else if (node.type.endsWith(".switch")) {
    output = evaluate(params.output, data);
    assert.ok(output >= 0 && output < params.numberOutputs);
  }
  history.set(name, result);
  const next = config.connections[name]?.main[output]?.[0]?.node;
  return next ? runNode(next, result, transform) : result;
}

export async function runTick(transform) {
  history.clear();
  return runNode("Processar fila a cada 10 segundos", {}, transform);
}

async function fromPanel(path, data, status = 200) {
  const response = await fetch(`${dashboard}/api/${path}`, data ? {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  } : {});
  assert.equal(response.status, status);
  const content = response.headers.get("Content-Type");
  return content.includes("application/json") ? response.json() : response.text();
}

const alterCompletion = (edit) => (_node, content) => {
  const body = typeof content === "string" ? JSON.parse(content) : content;
  const message = body?.choices?.[0]?.message;
  if (message) message.content = JSON.stringify(edit(JSON.parse(message.content)));
  return typeof content === "string" ? JSON.stringify(body) : body;
};

async function main() {
  const meta = await fromPanel("meta");
  assert.equal(meta.mode, "demo");
  const chat = await runNode("Receber briefing pelo chat", { chatInput: meta.example });
  const id = chat.output.match(/#project=([a-f0-9]{32})/)?.[1];
  assert.ok(id, "O chat deve encaminhar para um projeto.");
  const path = `projects/${id}`;
  assert.equal((await fromPanel(`${path}/report.md`, null, 409)).error.length > 0, true);
  const before = await fetch(dashboard + "/api/" + path);
  assert.equal(before.status, 200);
  const revision = before.headers.get("ETag");
  assert.match(revision, /^"\d+"$/);
  const unchanged = await fetch(dashboard + "/api/" + path, {headers: {"If-None-Match": revision}});
  assert.equal(unchanged.status, 304);
  assert.equal(await unchanged.text(), "");
  for (const [index, role] of meta.roles.entries()) {
    await runTick();
    if (index) await runTick();
    const project = await fromPanel(path);
    assert.equal(project.step, index);
    assert.equal(project.status, "review", `${role.name}: ${project.work.error}`);
    assert.deepEqual(await runTick(), { job: false });
    await fromPanel(`${path}/action`, {
      action: "approve",
      rev: project.rev,
      note: `Aceite registrado na simulação para ${role.name}.`,
      request_id: randomUUID(),
    });
  }
  const changed = await fetch(dashboard + "/api/" + path, {headers: {"If-None-Match": revision}});
  assert.equal(changed.status, 200);
  assert.notEqual(changed.headers.get("ETag"), revision);
  assert.equal((await changed.json()).status, "complete");
  const audit = await fromPanel(`${path}/audit`);
  const markdown = await fromPanel(`${path}/report.md`);
  const html = await fromPanel(`${path}/report.html`);
  assert.equal(audit.status, "complete");
  assert.equal(audit.jobs, 17);
  assert.equal(Object.keys(audit.approved).length, 9);
  assert.ok(html.includes("Matriz de rastreabilidade"));
  assert.ok(markdown.includes("TESTE-03"));
  const duplicate = await fromPanel("audit/import", audit);
  assert.equal(duplicate.imported, false);
  assert.equal(duplicate.project.id, id);
  await fromPanel("audit/import", {events: audit.events}, 422);

  const rnfBlocked = structuredClone(audit);
  rnfBlocked.id = randomUUID().replaceAll("-", "");
  rnfBlocked.step = 1;
  rnfBlocked.status = "failed";
  rnfBlocked.approved = { lead: audit.approved.lead };
  rnfBlocked.events = audit.events.slice(0, audit.events.findIndex(({step}) => step === "requirements"));
  rnfBlocked.work = { phase: "draft", candidate: null, review: null, previous: null, feedback: [],
    auto: 0, revisions: 0, questions_count: 0, failures: 3, patch: false,
    error: "Tipos obrigatórios ausentes: RNF", failed_stage: "contrato" };
  const reopenedRnf = (await fromPanel("audit/import", rnfBlocked, 201)).project;
  const rnfPath = `projects/${reopenedRnf.id}`;
  await fromPanel(`${rnfPath}/action`, {action: "retry", rev: reopenedRnf.rev, request_id: randomUUID()});
  await runTick(alterCompletion((proposal) => ({
    ...proposal, items: proposal.items.filter(({id}) => id.startsWith("RF-")),
  })));
  const incomplete = await fromPanel(rnfPath);
  assert.equal(incomplete.status, "queued");
  assert.deepEqual(incomplete.work.partial.items.map(({id}) => id), ["RF-01", "RF-02"]);
  await runTick(alterCompletion(() => ({required_items: {}})));
  await runTick();
  const readyRnf = await fromPanel(rnfPath);
  assert.equal(readyRnf.status, "review");
  assert.deepEqual(readyRnf.approved, reopenedRnf.approved);
  assert.deepEqual(readyRnf.work.candidate.items.slice(0, -1), incomplete.work.partial.items);
  assert.equal(readyRnf.work.candidate.items.at(-1).id, "RNF-01");
  assert.ok(readyRnf.events.some(({kind, data}) => kind === "types_completed" && data.origem === "preliminar"));
  assert.deepEqual(await runTick(), { job: false });
  await fromPanel(`${rnfPath}/action`, {action: "approve", rev: readyRnf.rev, request_id: randomUUID()});
  for (const role of meta.roles.slice(2)) {
    if (role.key === "ux") {
      await runTick(alterCompletion((proposal) => ({...proposal, items: proposal.items.map((item) =>
        item.id === "TELA-01" ? {...item, id: "TEL-01"} : item)})));
      const unfavorable = {verdict: "request_changes", summary: "Confira a exibição do conflito.",
        findings: ["TEL-01: ajuste o título da tela de conflito."]};
      await runTick(alterCompletion(() => unfavorable));
      const version = await fromPanel(rnfPath);
      assert.deepEqual(version.work.candidate.items.map(({id}) => id), ["JORNADA-01", "TELA-01"]);
      assert.deepEqual(version.work.review, unfavorable);
      await fromPanel(`${rnfPath}/action`, {action: "revise", rev: version.rev, request_id: randomUUID(),
        note: "Faça somente a alteração solicitada."});
      const changeTitle = "Tela de conflito de horários";
      await runTick(alterCompletion(() => ({edits: [{id: "TEL-01", field: "title", value: changeTitle}],
        additions: [], removals: []})));
      await runTick(alterCompletion(() => unfavorable));
      const revisedUx = await fromPanel(rnfPath);
      assert.deepEqual(revisedUx.work.candidate.items, version.work.candidate.items.map((item) =>
        item.id === "TELA-01" ? {...item, title: changeTitle} : item));
      assert.deepEqual(await runTick(), {job: false});
      const advanced = await fromPanel(`${rnfPath}/action`, {action: "approve_with_notes", rev: revisedUx.rev,
        request_id: randomUUID()});
      assert.equal(meta.roles[advanced.step].key, "business");
      assert.equal(advanced.approved.ux.approved_with_notes, true);
      assert.deepEqual(advanced.approved.ux.review, unfavorable);
      continue;
    }
    await runTick();
    await runTick();
    const current = await fromPanel(rnfPath);
    assert.equal(meta.roles[current.step].key, role.key);
    assert.equal(current.status, "review", `${role.name}: ${current.work.error}`);
    await fromPanel(`${rnfPath}/action`, {action: "approve", rev: current.rev, request_id: randomUUID()});
  }
  const completedRnf = await fromPanel(rnfPath);
  assert.equal(completedRnf.status, "complete");
  assert.equal(Object.keys(completedRnf.approved).length, 9);
  const repairedReport = await fromPanel(`${rnfPath}/report.md`);
  assert.match(repairedReport, /\| RNF-01 \| Proposta a validar[^\n]*\| TESTE-/);
  assert.match(repairedReport, /Aprovação humana com ressalva/);

  const legacy = structuredClone(audit);
  legacy.id = randomUUID().replaceAll("-", "");
  legacy.step = 6;
  legacy.status = "clarification";
  legacy.approved = Object.fromEntries(meta.roles.slice(0, 6).map(({key}) => [key, audit.approved[key]]));
  legacy.events = audit.events.slice(0, audit.events.findIndex(({step}) => step === "qa"));
  legacy.work = {
    phase: "draft", candidate: {status: "needs_input", title: "Dúvida de teste",
      summary: "Aguardando detalhes para testar horários.", assumptions: [], risks: [],
      questions: ["Como priorizar horários alternativos?"], items: []},
    review: null, previous: null, feedback: [], auto: 0, revisions: 0,
    questions_count: 3, failures: 0, error: "", failed_stage: "",
  };
  const imported = await fromPanel("audit/import", legacy, 201);
  assert.equal(imported.imported, true);
  assert.deepEqual(imported.project.approved, legacy.approved);
  assert.equal(imported.project.status, "queued");
  await runTick();
  await runTick();
  const recovered = await fromPanel("projects/" + legacy.id);
  assert.equal(recovered.step, 6);
  assert.equal(recovered.status, "review");
  assert.equal(recovered.work.candidate.status, "proposal");
  const stalled = structuredClone(legacy);
  stalled.id = randomUUID().replaceAll("-", "");
  stalled.status = "review";
  stalled.work = {
    ...recovered.work,
    candidate: structuredClone(recovered.work.candidate),
    review: { verdict: "request_changes", summary: "Plano anterior precisa de ações concretas.",
      findings: ["TESTE-01: indique como executar as reservas concorrentes."] },
    revisions: 6,
  };
  stalled.work.candidate.items[0].detail = "Testar a concorrência.";
  const past = (await fromPanel("audit/import", stalled, 201)).project;
  const resumed = await fromPanel(`projects/${past.id}/action`, {
    action: "redo_qa", rev: past.rev, request_id: randomUUID(),
  });
  assert.equal(resumed.status, "queued");
  assert.deepEqual(resumed.approved, past.approved);
  await runTick();
  await runTick();
  const updated = await fromPanel(`projects/${past.id}`);
  assert.equal(updated.status, "review");
  assert.match(updated.work.candidate.items[0].detail, /Dado .+\nQuando /);
  const afterQa = await fromPanel(`projects/${past.id}/action`, {
    action: "approve", rev: updated.rev, request_id: randomUUID(),
  });
  assert.equal(meta.roles[afterQa.step].key, "pm");
  await runTick(alterCompletion((proposal) => {
    proposal.items[1].id = proposal.items[0].id;
    proposal.items[2].id = "risco_1";
    return proposal;
  }));
  await runTick(alterCompletion(() => ({
    verdict: "request_changes", summary: "Detalhar o primeiro marco.",
    findings: ["MARCO-01: especifique a condição de saída."],
  })));
  const blockedPm = await fromPanel(`projects/${past.id}`);
  assert.equal(blockedPm.status, "review");
  assert.equal(blockedPm.work.review.verdict, "request_changes");
  assert.deepEqual(blockedPm.work.candidate.items.map(({id}) => id), ["MARCO-01", "MARCO-02", "RISCO-01"]);
  assert.deepEqual(await runTick(), {job: false});
  await fromPanel(`projects/${past.id}/action`, {
    action: "revise", rev: blockedPm.rev, note: "Aplique os ajustes solicitados no parecer.",
    request_id: randomUUID(),
  });
  await runTick();
  await runTick();
  const revisedPm = await fromPanel(`projects/${past.id}`);
  const [changedMilestone, ...preserved] = revisedPm.work.candidate.items;
  assert.match(changedMilestone.title, /Revisão do exemplo/);
  assert.deepEqual(preserved, blockedPm.work.candidate.items.slice(1));
  const afterPm = await fromPanel(`projects/${past.id}/action`, {
    action: "approve", rev: revisedPm.rev, request_id: randomUUID(),
  });
  assert.equal(meta.roles[afterPm.step].key, "writer");
  const logo = await fetch(dashboard + "/logo.png");
  assert.equal(logo.headers.get("Content-Type"), "image/png");
  assert.ok((await logo.arrayBuffer()).byteLength > 100);
  for (const filename of ["rubik-bold.ttf", "open-sans-regular.ttf", "open-sans-semibold.ttf"]) {
    const font = await fetch(dashboard + "/fonts/" + filename);
    assert.equal(font.headers.get("Content-Type"), "font/ttf");
    assert.ok((await font.arrayBuffer()).byteLength > 1000);
  }
  assert.equal((await fetch(dashboard + "/fonts/missing.ttf")).status, 404);
  if (process.argv[2]) {
    const directory = resolve(process.argv[2]);
    await writeFile(resolve(directory, "Relatorio_Demo_Barbearia.html"), html);
    await writeFile(resolve(directory, "Relatorio_Demo_Barbearia.md"), markdown);
    await writeFile(resolve(directory, "Auditoria_Demo_Barbearia.json"), JSON.stringify(audit, null, 2) + "\n");
  }
  console.log("OK: ciclo padrão, RNF ausente, TEL-01 corrigido, ajuste pontual, avanço com ressalva até o relatório, retomada do QA e IDs duplicados no Gerente.");
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await main();
}
