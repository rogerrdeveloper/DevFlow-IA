"use strict";

const $ = (id) => document.getElementById(id);
const labels = {
  queued: "Na fila", running: "Em execução", review: "Aguardando sua decisão",
  clarification: "Aguardando esclarecimento", failed: "Pausado por falha",
  complete: "Relatório concluído", cancelled: "Cancelado",
};
const eventLabels = {
  brief: "Briefing", proposal: "Proposta", technical_review: "Parecer técnico",
  questions: "Esclarecimento", approved: "Aprovação", revision: "Pedido de ajustes",
  answered: "Resposta", continued: "Orientação", reopened: "Reabertura", qa_fallback: "Cobertura de testes",
  types_missing: "Complemento pendente", types_completed: "Proposta complementada",
  review_unavailable: "Revisão humana", draft_fallback: "Proposta preliminar", patch_unavailable: "Ajuste não aplicado",
};
const initials = {
  lead: "TL", requirements: "RQ", architecture: "AR", ux: "UX", business: "LN",
  frontend: "UI", qa: "QA", pm: "GP", writer: "RT",
};
let meta;
let selected;
let pending = false;
let requestSequence = 0;
let projectListKey;
let lastSidebarLoad = 0;
let historyId;
let renderedEvents = 0;
let activeRail;
let inferenceStarted;

function el(tag, value, className) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  if (className) element.className = className;
  return element;
}

function link(text, href, kind = "") {
  const a = el("a", text, kind);
  a.href = href;
  return a;
}

function flash(text, error = false, id = "message") {
  const element = $(id);
  element.textContent = text;
  element.hidden = !text;
  element.classList.toggle("error", error);
}

async function api(path, data, revision) {
  const options = data === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
  if (revision !== undefined) options.headers = { "If-None-Match": '"' + revision + '"' };
  const response = await fetch("/api/" + path, options);
  if (response.status === 304) return undefined;
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || "O painel local não respondeu.");
  return payload;
}

function route(id) {
  return id ? "#project=" + id : "#";
}

function activeId() {
  const id = new URLSearchParams(location.hash.slice(1)).get("project");
  return /^[a-f0-9]{32}$/.test(id || "") ? id : null;
}

function selectProject(id) {
  if (activeId() === id) return refresh();
  location.hash = route(id);
}

function updateSidebar(projects, id) {
  const key = JSON.stringify([id, projects.map(({ id, title }) => [id, title])]);
  if (key === projectListKey) return;
  projectListKey = key;
  $("project-list").replaceChildren(...projects.map((project) => {
    const li = el("li");
    const a = link(project.title, route(project.id));
    a.title = project.title;
    if (project.id === id) a.setAttribute("aria-current", "page");
    a.addEventListener("click", () => closeRail());
    li.append(a);
    return li;
  }));
  if (!projects.length) $("project-list").append(el("li", "Nenhuma conversa ainda", "list-empty"));
}

async function refresh(background = false) {
  const sequence = ++requestSequence;
  const id = activeId();
  const cached = selected?.id === id ? selected : undefined;
  const loadSidebar = !background || Date.now() - lastSidebarLoad >= 10_000;
  try {
    const [list, response] = await Promise.all([
      loadSidebar ? api("projects") : null,
      id ? api("projects/" + id, undefined, cached?.rev) : null,
    ]);
    if (sequence !== requestSequence || id !== activeId()) return;
    if (list) {
      lastSidebarLoad = Date.now();
      updateSidebar(list.projects, id);
    }
    const project = response === undefined ? cached : response;
    if (selected === undefined || selected?.id !== project?.id || selected?.rev !== project?.rev) {
      setProject(project);
    }
  } catch (error) {
    if (sequence === requestSequence) flash(error.message, true);
  }
}

async function poll() {
  if (!pending && !document.hidden) await refresh(true);
  setTimeout(poll, 2500);
}

function setProject(project) {
  const switched = selected?.id !== project?.id;
  const area = $("scroller");
  const wasAtEnd = area.scrollHeight - area.scrollTop - area.clientHeight < 110;
  selected = project;
  if (switched) {
    $("chat-input").value = "";
    $("reopen-note").value = "";
    $("reopen-box").open = false;
    $("project-files").open = false;
  }
  render(project);
  if (switched && project) $("project-name").focus({ preventScroll: true });
  if (project && (switched || wasAtEnd)) area.scrollTop = area.scrollHeight;
}

function list(parent, title, values) {
  if (!Array.isArray(values) || !values.length) return;
  parent.append(el("strong", title));
  const ul = el("ul");
  for (const value of values) if (typeof value === "string") ul.append(el("li", value));
  parent.append(ul);
}

function packet(turn, payload, event) {
  if (!payload || typeof payload !== "object") return;
  if (event.kind === "proposal" && Array.isArray(payload.items) && typeof payload.summary === "string") {
    turn.append(el("h3", event.detail), el("p", payload.summary));
    const detail = el("details");
    detail.append(el("summary", "Ver detalhes da proposta"));
    for (const item of payload.items) {
      if (!item || typeof item.title !== "string") continue;
      const section = el("section");
      section.append(el("h4", item.id + " · " + item.title), el("p", item.detail),
                     el("p", "Aceite · " + item.acceptance));
      if (Array.isArray(item.refs) && item.refs.length) {
        section.append(el("small", "Vínculos · " + item.refs.join(", ")));
      }
      detail.append(section);
    }
    list(detail, "Premissas", payload.assumptions);
    list(detail, "Riscos e pendências", payload.risks);
    turn.append(detail);
    return;
  }
  turn.append(el("p", event.detail));
  if (event.kind === "questions") list(turn, "Perguntas", payload.questions);
  if (event.kind === "technical_review") list(turn, "Pontos de atenção", payload.findings);
  if (event.kind === "qa_fallback" && Array.isArray(payload.requisitos)) {
    turn.append(el("small", "Requisitos incluídos · " + payload.requisitos.join(", ")));
  }
}

function messageRow(event) {
  const client = event.actor === "Cliente";
  const system = event.actor === "DevFlow" || event.kind === "running";
  const row = el("li", undefined, "message-row" + (client ? " client" : "") + (system ? " system" : "")
    + (event.kind === "failure" ? " failure" : ""));
  if (!client) {
    const avatar = el("div", system ? undefined : initials[event.kind === "technical_review" ? "lead" : event.step], "avatar");
    avatar.setAttribute("aria-hidden", "true");
    if (system) {
      const logo = el("img");
      logo.src = "/logo.png";
      logo.alt = "";
      avatar.append(logo);
    }
    row.append(avatar);
  }
  const turn = el("article", undefined, "turn");
  const header = el("header");
  header.append(el("strong", client ? "Você" : event.actor));
  const tag = event.kind === "approved" && event.data?.with_notes ? "Aprovação com ressalva" : eventLabels[event.kind];
  if (tag) header.append(el("span", tag, "tag"));
  const when = new Date(event.at);
  if (Number.isFinite(when.getTime())) {
    const time = el("time", when.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }));
    time.dateTime = when.toISOString();
    time.title = when.toLocaleString("pt-BR");
    header.append(time);
  }
  turn.append(header);
  if (event.data && ["proposal", "questions", "technical_review", "qa_fallback"].includes(event.kind)) {
    packet(turn, event.data, event);
  } else {
    turn.append(el("p", event.detail));
  }
  row.append(turn);
  return row;
}

function timeline(project) {
  const messageList = $("messages");
  if (historyId !== project.id || renderedEvents > project.events.length) {
    messageList.replaceChildren(messageRow({
      kind: "brief", actor: "Cliente", detail: project.briefing, at: project.created_at,
    }));
    historyId = project.id;
    renderedEvents = 0;
  }
  for (const event of project.events.slice(renderedEvents)) {
    if (event.kind !== "briefing") messageList.append(messageRow(event));
  }
  renderedEvents = project.events.length;
}

function awaitingInput(p) {
  return p.status === "clarification" || (p.status === "failed" && p.work.failed_stage === "esclarecimento");
}

function legacyQuestions(p) {
  return awaitingInput(p) && (p.step > 1 || p.work.questions_count > 1);
}

function button(text, fn, style = "quiet") {
  const result = el("button", text, style);
  result.type = "button";
  result.addEventListener("click", fn);
  return result;
}

function renderTeam(p) {
  const count = Object.keys(p?.approved || {}).length;
  $("progress").value = count;
  $("team-progress").textContent = count + " de " + meta.roles.length + " etapas aprovadas";
  $("steps").replaceChildren(...meta.roles.map((step, index) => {
    const item = el("li");
    let state = "Aguardando";
    const approved = Boolean(p?.approved[step.key]);
    if (approved) {
      state = "Aprovada";
      item.className = "approved";
    } else if (p?.step === index) {
      state = labels[p.status];
      item.setAttribute("aria-current", "step");
    }
    const body = el("div");
    body.append(el("div", step.name, "step-name"), el("small", state));
    const badge = el("span", approved ? "✓" : undefined, "step-indicator");
    badge.setAttribute("aria-hidden", "true");
    item.append(badge, body);
    return item;
  }));
}

function updateElapsed() {
  if (!Number.isFinite(inferenceStarted)) return;
  const seconds = Math.max(0, Math.floor((Date.now() - inferenceStarted) / 1000));
  const display = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  if ($("elapsed").textContent !== display) $("elapsed").textContent = display;
}

function renderActivity(project, role) {
  const state = project?.status;
  const running = state === "running";
  const active = running || state === "queued";
  const activity = $("activity");
  activity.hidden = !active;
  activity.dataset.state = active ? state : "";
  if (!active) {
    $("activity-text").textContent = "";
  } else {
    const description = !running ? "Na fila · " + role
      : project.work.phase === "review" ? "Tech Lead está revisando " + role
      : project.work.partial ? role + " está completando os itens obrigatórios"
      : role + " está preparando a proposta";
    if ($("activity-text").textContent !== description) $("activity-text").textContent = description;
  }
  inferenceStarted = running ? Date.parse(project.events.findLast((event) => event.kind === "running")?.at) : undefined;
  $("elapsed").hidden = !Number.isFinite(inferenceStarted);
  updateElapsed();
}

function render(p) {
  renderTeam(p);
  $("workspace").classList.toggle("has-project", Boolean(p));
  $("team").hidden = !p;
  $("team-toggle").hidden = !p;
  $("project-files").hidden = !p;
  $("empty").hidden = Boolean(p);
  $("project").hidden = !p;
  $("project-name").textContent = p?.title || "Nova conversa";
  $("state").hidden = !p;
  renderFiles(p);
  $("context-actions").replaceChildren();
  const input = $("chat-input");
  let hint = "Informe objetivo, público e regras principais.";
  let placeholder = "Descreva seu projeto…";
  let label = "Briefing do projeto";
  let compose = true;
  const reopening = $("reopen-box");
  reopening.hidden = true;
  renderActivity(p, p ? meta.roles[p.step].name : "");
  if (p) {
    const role = meta.roles[p.step].name;
    $("state").textContent = labels[p.status] + " · " + role;
    timeline(p);
    const wait = awaitingInput(p);
    const canAnswer = wait && !legacyQuestions(p);
    const busy = p.status === "queued" || p.status === "running";
    const actions = $("context-actions");
    compose = canAnswer || p.status === "review";
    if (p.status === "complete") {
      actions.append(link("Ver relatório", "/api/projects/" + p.id + "/report.html", "primary"));
    }
    if (p.status === "review") {
      hint = "Envie uma orientação para pedir ajustes.";
      label = "Feedback para o agente";
      placeholder = "O que precisa ser ajustado?";
      if (p.work.review?.verdict === "recommend_approval") {
        actions.append(button("Aprovar etapa", () => perform("approve"), "primary"));
      } else if (p.work.review?.verdict === "request_changes") {
        if (p.work.failed_stage === "parecer") {
          hint = "Confira a proposta antes de avançar. Você pode registrar uma ressalva ou pedir outro parecer.";
          if (p.jobs < 180) actions.append(button("Repetir parecer técnico", () => perform("retry")));
        } else if (p.work.failed_stage === "elaboração") {
          hint = "Revise a proposta preliminar. Você pode avançar com ressalva ou orientar um ajuste pontual.";
          if (p.jobs < 180) actions.append(button("Tentar elaboração com IA", () => perform("retry")));
        } else {
          hint = "Autorize os ajustes do parecer ou avance com ressalva. A observação é opcional.";
          actions.append(button("Autorizar retrabalho", () =>
            perform("revise", input.value.trim() || "Aplique os ajustes solicitados no parecer.")));
        }
        actions.append(button("Avançar com ressalva", () => perform("approve_with_notes", input.value.trim()), "primary"));
      }
    }
    if (wait) {
      hint = "Sua resposta entra no histórico e segue para o agente.";
      label = "Resposta ao agente";
      placeholder = "Responda às perguntas do agente…";
      actions.append(button("Continuar com as informações disponíveis", () => perform("continue"), "primary"));
    }
    if (p.status === "failed" && !wait && p.jobs < 180) {
      actions.append(button("Tentar novamente", () => perform("retry"), "primary"));
    }
    if (p.status === "failed" && meta.mode === p.mode) {
      actions.append(button(p.work.phase === "review" || p.work.patch ? "Revisar proposta disponível" :
        "Usar proposta preliminar", () => perform("use_draft")));
    }
    if (meta.roles[p.step].key === "qa" && p.jobs < 180 &&
        (wait || p.status === "failed" ||
          (p.status === "review" && p.work.revisions >= 6 && p.work.review?.verdict === "request_changes"))) {
      actions.append(button("Refazer plano de testes", () => perform("redo_qa")));
    }
    if (!["complete", "cancelled"].includes(p.status)) {
      actions.append(button("Cancelar projeto", () => {
        if (confirm("Cancelar este projeto? O histórico continuará disponível.")) perform("cancel");
      }, "quiet danger"));
    }
    const targets = meta.roles.filter((stage) => p.approved[stage.key]);
    const oldTarget = $("reopen-target").value;
    reopening.hidden = busy || p.status === "cancelled" || !targets.length;
    if (!reopening.hidden) {
      $("reopen-target").replaceChildren(...targets.map((step) => {
        const option = el("option", step.name);
        option.value = step.key;
        return option;
      }));
      if (targets.some((step) => step.key === oldTarget)) $("reopen-target").value = oldTarget;
      else $("reopen-target").selectedIndex = targets.length - 1;
    }
  }
  $("composer").hidden = !compose;
  $("input-label").textContent = label;
  $("composer-hint").textContent = hint;
  input.placeholder = placeholder;
  input.maxLength = p ? 1000 : 5500;
  input.minLength = p ? (p.status === "review" ? 5 : 3) : 35;
}

function renderFiles(project) {
  const reports = $("reports");
  const key = project ? project.id + ":" + (project.status === "complete") : "";
  if (reports.dataset.project === key) return;
  reports.dataset.project = key;
  reports.replaceChildren();
  if (!project) return;
  const path = "/api/projects/" + project.id;
  if (project.status === "complete") {
    reports.append(link("Ver relatório", path + "/report.html", "link-button"),
                   link("Baixar Markdown", path + "/report.md", "link-button"));
  }
  reports.append(link("Exportar auditoria", path + "/audit", "link-button"));
}

async function perform(action, note = "", target = null) {
  if (!selected || pending || activeId() !== selected.id) return;
  pending = true;
  if (action === "answer" || action === "revise") setSending(true);
  const project = selected;
  try {
    const updated = await api("projects/" + project.id + "/action", {
      action, rev: project.rev, note, target, request_id: crypto.randomUUID(),
    });
    if (activeId() === project.id) {
      if (["answer", "revise", "approve", "approve_with_notes", "continue"].includes(action)) $("chat-input").value = "";
      if (action === "reopen") {
        $("reopen-note").value = "";
        $("reopen-box").open = false;
      }
      flash("");
      setProject(updated);
    }
  } catch (error) {
    flash(error.message, true);
  } finally {
    setSending(false);
    pending = false;
    await refresh();
  }
}

function railToggle(rail) {
  return $(rail === "sidebar" ? "menu-toggle" : "team-toggle");
}

function closeRail(restoreFocus = false) {
  if (!activeRail) return;
  const rail = $(activeRail);
  const toggle = railToggle(activeRail);
  rail.classList.remove("open");
  rail.removeAttribute("role");
  rail.removeAttribute("aria-modal");
  toggle.setAttribute("aria-expanded", "false");
  $("main").inert = $("sidebar").inert = $("team").inert = false;
  $("scrim").hidden = true;
  activeRail = undefined;
  if (restoreFocus) toggle.focus();
}

function openRail(name) {
  closeRail();
  activeRail = name;
  const rail = $(name);
  rail.classList.add("open");
  rail.setAttribute("role", "dialog");
  rail.setAttribute("aria-modal", "true");
  railToggle(name).setAttribute("aria-expanded", "true");
  $("main").inert = true;
  $(name === "sidebar" ? "team" : "sidebar").inert = true;
  $("scrim").hidden = false;
  $(name + "-close").focus();
}

function setSending(busy) {
  const send = $("send");
  send.disabled = busy;
  send.setAttribute("aria-busy", String(busy));
}

async function importAudit(event) {
  event.preventDefault();
  const file = $("audit-file").files[0];
  const pasted = $("audit-json").value.trim();
  $("import-submit").disabled = true;
  try {
    if (file && file.size > 8_000_000) throw new Error("A auditoria excede o limite de 8 MB.");
    const raw = (pasted || (file ? await file.text() : "")).trim();
    if (!raw) throw new Error("Selecione o arquivo ou cole o JSON.");
    const content = raw.replace(/^\x60\x60\x60(?:json)?\s*/i, "").replace(/\s*\x60\x60\x60$/, "");
    let audit;
    try {
      audit = JSON.parse(content);
    } catch {
      throw new Error("O conteúdo não é JSON válido. Exporte o arquivo em Auditoria no painel antigo.");
    }
    const result = await api("audit/import", audit);
    $("import-dialog").close();
    $("import-form").reset();
    closeRail();
    flash(result.imported ? "Auditoria importada. A etapa recuperada aparece nesta conversa."
      : "Este projeto já está na sua lista. A versão atual foi aberta.");
    selectProject(result.project.id);
  } catch (error) {
    flash(error.message, true, "import-error");
  } finally {
    $("import-submit").disabled = false;
  }
}

async function sendMessage(event) {
  event.preventDefault();
  if (pending || activeId() !== (selected?.id || null)) return;
  const text = $("chat-input").value.trim();
  if (selected) {
    const action = awaitingInput(selected) ? "answer" : "revise";
    return perform(action, text);
  }
  pending = true;
  setSending(true);
  try {
    const p = await api("projects", { briefing: text, request_id: crypto.randomUUID() });
    $("chat-input").value = "";
    flash("");
    selectProject(p.id);
  } catch (error) {
    flash(error.message, true);
  } finally {
    setSending(false);
    pending = false;
  }
}

async function init() {
  try {
    meta = await api("meta");
    $("mode").textContent = meta.mode === "demo" ? "Demonstração" : "LM Studio · local";
    $("menu-toggle").addEventListener("click", () => openRail("sidebar"));
    $("team-toggle").addEventListener("click", () => openRail("team"));
    for (const id of ["sidebar-close", "team-close", "scrim"]) {
      $(id).addEventListener("click", () => closeRail(true));
    }
    for (const [rail, width] of [["sidebar", 725], ["team", 1089]]) {
      matchMedia("(max-width: " + width + "px)").addEventListener("change", (event) => {
        if (!event.matches && activeRail === rail) closeRail();
      });
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && activeRail && !$("import-dialog").open) closeRail(true);
    });
    $("example").addEventListener("click", () => {
      $("chat-input").value = meta.example;
      $("chat-input").focus();
    });
    $("import-open").addEventListener("click", () => {
      flash("", false, "import-error");
      $("import-dialog").showModal();
    });
    $("import-form").addEventListener("submit", importAudit);
    $("reopen-form").addEventListener("submit", (event) => {
      event.preventDefault();
      perform("reopen", $("reopen-note").value.trim(), $("reopen-target").value);
    });
    $("composer").addEventListener("submit", sendMessage);
    $("chat-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        $("composer").requestSubmit();
      }
    });
    window.addEventListener("hashchange", () => {
      if (!activeId()) flash("");
      closeRail();
      refresh();
    });
    await refresh();
    setTimeout(poll, 2500);
    setInterval(updateElapsed, 1000);
  } catch (error) {
    flash(error.message, true);
  }
}

void init();
