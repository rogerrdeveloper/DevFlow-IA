// Verifica a lógica da interface em um DOM mínimo, sem depender de um navegador.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import vm from "node:vm";

class Element {
  children = [];
  dataset = {};
  attributes = new Map();
  listeners = new Map();
  textContent = "";
  hidden = false;
  inert = false;

  classList = new Set();
  constructor() {
    this.classList.remove = (name) => this.classList.delete(name);
    this.classList.toggle = (name, value) => value ? this.classList.add(name) : this.classList.delete(name);
  }

  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(key, value) { this.attributes.set(key, value); }
  removeAttribute(key) { this.attributes.delete(key); }
  addEventListener(key, listener) { this.listeners.set(key, listener); }
  focus() { focused = this; }
}

let focused;
let request;
const elements = new Map();
const get = (id) => {
  if (!elements.has(id)) elements.set(id, new Element());
  return elements.get(id);
};
const source = await readFile(new URL("../app/ui.js", import.meta.url), "utf-8");
const now = Date.now();
const ctx = vm.createContext({
  Date: class extends Date { static now() { return now; } },
  document: {getElementById: get, createElement: () => new Element()},
  fetch: async (path, options) => {
    request = {path, options};
    return new Response(null, {status: 304});
  },
});
vm.runInContext(source.replace(/\bvoid init\(\);\s*$/, ""), ctx);

const at = new Date(now - 75_000).toISOString();
const p = {id: "a", briefing: "Agendamento para uma barbearia.", created_at: at, status: "queued",
  work: {phase: "draft"}, events: [{kind: "briefing", actor: "Cliente", at}]};
ctx.project = p;
const run = (expression) => vm.runInContext(expression, ctx);

run('timeline(project); renderActivity(project, "Engenheiro de testes")');
const chat = get("messages");
const briefing = chat.children[0];
assert.equal(chat.children.length, 1);
assert.equal(get("activity").dataset.state, "queued");
assert.equal(get("activity-text").textContent, "Na fila · Engenheiro de testes");
assert.equal(get("elapsed").hidden, true);

p.events.push({kind: "running", actor: "Engenheiro de testes", detail: "Elaboração iniciada.", at});
p.status = "running";
run('timeline(project); renderActivity(project, "Engenheiro de testes")');
assert.equal(chat.children.length, 2);
assert.equal(chat.children[0], briefing);
assert.equal(get("activity").dataset.state, "running");
assert.equal(get("elapsed").textContent, "1:15");

p.work.partial = {items: [{id: "RF-01"}]};
run('renderActivity(project, "Analista de requisitos")');
assert.match(get("activity-text").textContent, /completando os itens obrigatórios/);
p.work.partial = null;

p.work.phase = "review";
run('renderActivity(project, "Engenheiro de testes")');
assert.match(get("activity-text").textContent, /^Tech Lead está revisando/);
p.status = "review";
run('renderActivity(project, "Engenheiro de testes")');
assert.equal(get("activity").hidden, true);
assert.equal(get("elapsed").hidden, true);

p.id = "b";
run("timeline(project)");
assert.equal(chat.children.length, 2);
assert.notEqual(chat.children[0], briefing);

run('openRail("sidebar")');
assert.equal(get("main").inert, true);
assert.equal(get("sidebar").attributes.get("role"), "dialog");
assert.equal(focused, get("sidebar-close"));
run("closeRail(true)");
assert.equal(get("main").inert, false);
assert.equal(get("scrim").hidden, true);
assert.equal(focused, get("menu-toggle"));

assert.equal(await run('api("projects/a", undefined, 12)'), undefined);
assert.equal(request.options.headers["If-None-Match"], '"12"');

ctx.actions = [];
Object.assign(p, {step: 0, jobs: 4, approved: {}, mode: "demo"});
get("chat-input").value = "";
p.work.review = {verdict: "request_changes"};
run('meta = {mode: "demo", roles: [{key: "ux", name: "Designer de interface"}]}; perform = (...args) => actions.push(args); render(project)');
const advance = get("context-actions").children.find((node) => node.textContent === "Avançar com ressalva");
assert.ok(advance);
advance.listeners.get("click")();
assert.deepEqual(Array.from(ctx.actions[0]), ["approve_with_notes", ""]);
p.status = "failed";
p.work.phase = "draft";
run("render(project)");
const preliminary = get("context-actions").children.find((node) => node.textContent === "Usar proposta preliminar");
assert.ok(preliminary);
preliminary.listeners.get("click")();
assert.deepEqual(Array.from(ctx.actions[1]), ["use_draft"]);
console.log("OK: fila, histórico, resposta 304 e ações de avanço com ressalva e proposta preliminar.");
