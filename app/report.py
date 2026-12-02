"""Consolidação do relatório a partir das versões formalmente aprovadas."""

from html import escape
import re

from agents import ORDER, ROLES, SECTIONS


def md(text):
    escaped = escape(str(text), quote=False)
    escaped = re.sub(r"([\\`*_{}\[\]()|])", r"\\\1", escaped)
    return "\n".join(re.sub(r"^(\s*)([#>+\-]|[0-9]+\.) ", r"\1\\\2 ", line)
                     for line in escaped.split("\n"))


def trace(project):
    sources = project["approved"]
    requirements = sources["requirements"]["proposal"]["items"]
    by_req = {item["id"]: [] for item in requirements}
    non_tests = {item["id"]: [] for item in requirements}
    lineage = {}
    for role in ORDER:
        for item in sources[role]["proposal"]["items"]:
            refs = set(item["refs"])
            inherited = refs.union(*(lineage.get(ref, set()) for ref in refs))
            lineage[item["id"]] = inherited
            for requirement in by_req.keys() & inherited:
                if role == "qa" and item["id"].startswith("TESTE-"):
                    if requirement in refs:
                        by_req[requirement].append(item["id"])
                elif role in {"architecture", "ux", "business", "frontend"}:
                    non_tests[requirement].append(item["id"])
    return [(item["id"], item["title"], ", ".join(non_tests[item["id"]]) or "Sem vínculo registrado",
             ", ".join(by_req[item["id"]]) or "Sem caso registrado") for item in requirements]


def approvals(project):
    for role in ORDER:
        record = project["approved"][role]
        note = record["note"] or "—"
        if record.get("approved_with_notes") is True:
            note = "Aprovação humana com ressalva · " + note
        yield ROLES[role][0], record["accepted_at"], record["review"]["summary"], note


def statuses(project):
    note = ("Execução com respostas de demonstração predefinidas." if project["mode"] == "demo"
            else "Projeto em modo LM Studio local.")
    if any(event["kind"] == "draft_fallback" for event in project["events"]):
        note += " O histórico registra a elaboração de propostas preliminares para decisão humana."
    return note + " Os testes descritos são especificações de aceite para a futura implementação."


def to_markdown(project):
    approved = project["approved"]
    out = [f'# {md(project["title"])}', "", "Proposta técnica · DevFlow AI",
           "", f'Projeto `{project["id"]}` · Emitido em {project["updated_at"]}', "", statuses(project),
           "", "## Resumo executivo", "", md(approved["writer"]["proposal"]["summary"]),
           "", "## Briefing do cliente", "", md(project["briefing"]), ""]
    if project["inputs"]:
        out.extend(["### Esclarecimentos e mudanças de direção", ""])
        for record in project["inputs"]:
            out.append(f'- **{md(ROLES[record["etapa"]][0])}** · {md(record["resposta"]).replace(chr(10), " ")}')
        out.append("")
    for index, role in enumerate(ORDER, start=1):
        item = approved[role]["proposal"]
        out.extend([f'## {index}. {SECTIONS[role]}', "", f'**{md(item["title"])}**', ""])
        if role != "writer":
            out.extend([md(item["summary"]), ""])
        for section in item["items"]:
            out.extend([f'### {section["id"]} · {md(section["title"])}', "", md(section["detail"]), "",
                        f'**Aceite** · {md(section["acceptance"])}', ""])
            if section["refs"]:
                out.extend(["**Vínculos** · " + ", ".join(section["refs"]), ""])
        for field, title in (("assumptions", "Premissas"), ("risks", "Riscos e pendências")):
            if item[field]:
                out.extend([f"**{title}**", "", *["- " + md(value).replace("\n", " ") for value in item[field]], ""])
    out.extend(["## Matriz de rastreabilidade", "", "| ID | Requisito | Artefatos de projeto | Testes previstos |",
                "| --- | --- | --- | --- |"])
    for row in trace(project):
        out.append("| " + " | ".join(md(value).replace("\n", " ") for value in row) + " |")
    out.extend(["", "## Aprovações", "", "| Responsável pela entrega | Aceite do cliente (UTC) | Parecer técnico | Observação |",
                "| --- | --- | --- | --- |"])
    for row in approvals(project):
        out.append("| " + " | ".join(md(value).replace("\n", " ") for value in row) + " |")
    return "\n".join(out) + "\n"


PRINT_CSS = """
:root{color-scheme:light;--ink:#152639;--dim:#47586d;--line:#dce5ed;--brand:#075e64}
*{box-sizing:border-box}
body{font:15px/1.6 system-ui,Segoe UI,sans-serif;margin:0;background:#eef3f7;color:var(--ink)}
main{max-width:1000px;margin:36px auto;background:white;padding:58px 70px}
header{border-bottom:4px solid var(--brand);padding-bottom:27px;margin-bottom:32px}
h1,h2,h3{line-height:1.18;color:var(--ink)}
h1{font-size:clamp(36px,6vw,65px);margin:16px 0;letter-spacing:-.045em}
h2{font-size:27px;margin:34px 0 15px;letter-spacing:-.024em}
h3{font-size:18px;margin:0 0 8px}
section,article{margin-top:20px}
article{padding:15px 21px;border-left:3px solid #7eb5af;background:#f4f8f8;break-inside:avoid}
article p{margin:8px 0}
p,li,td{overflow-wrap:anywhere;white-space:pre-line}
small,.sub{color:var(--dim)}
.brand{color:var(--brand);font-weight:750;letter-spacing:.14em;font-size:12px}
table{width:100%;border-collapse:collapse;margin:16px 0;font-size:13px}
th,td{text-align:left;vertical-align:top;padding:9px;border-bottom:1px solid var(--line)}
th{background:#edf4f4;color:var(--brand)}
button{float:right;background:var(--brand);color:white;border:0;padding:11px 16px;border-radius:4px;cursor:pointer}
nav{display:grid;gap:5px;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));padding:16px 0;border-block:1px solid var(--line)}
nav a{color:var(--brand)}
@media(max-width:650px){main{margin:0;padding:23px 18px}table{font-size:12px}}
@media print{body{background:white}main{max-width:none;margin:0;padding:0}button{display:none}
 h2,h3{break-after:avoid}tr{break-inside:avoid}thead{display:table-header-group}nav{display:none}
 @page{size:A4;margin:15mm}}
"""


def to_html(project):
    approved = project["approved"]
    out = ['<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           f'<title>{escape(project["title"])} · DevFlow AI</title><style>{PRINT_CSS}</style></head><body><main>',
           '<header><button type="button" onclick="window.print()">Imprimir / salvar PDF</button>',
           f'<div class="brand">DEVFLOW AI · PROPOSTA TÉCNICA</div><h1>{escape(project["title"])}</h1>',
           f'<small>Projeto {project["id"]} · Emissão {escape(project["updated_at"])}</small>',
           f'<p class="sub">{escape(statuses(project))}</p></header>',
           '<nav aria-label="Seções do relatório"><a href="#resumo">Resumo executivo</a>',
           *[f'<a href="#{role}">{escape(SECTIONS[role])}</a>' for role in ORDER],
           '<a href="#matrix">Matriz de rastreabilidade</a><a href="#approvals">Aprovações</a></nav>',
           f'<section id="resumo"><h2>Resumo executivo</h2><p>{escape(approved["writer"]["proposal"]["summary"])}</p></section>',
           f'<section><h2>Briefing do cliente</h2><p>{escape(project["briefing"])}</p></section>']
    if project["inputs"]:
        out.append("<section><h2>Esclarecimentos e mudanças de direção</h2><ul>")
        for item in project["inputs"]:
            out.append(f'<li><b>{escape(ROLES[item["etapa"]][0])}</b> · {escape(item["resposta"])}</li>')
        out.append("</ul></section>")
    for index, role in enumerate(ORDER, start=1):
        packet = approved[role]["proposal"]
        out.append(f'<section id="{role}"><h2>{index}. {escape(SECTIONS[role])}</h2><p><b>{escape(packet["title"])}</b></p>')
        if role != "writer":
            out.append(f'<p>{escape(packet["summary"])}</p>')
        for item in packet["items"]:
            out.extend([f'<article><h3>{item["id"]} · {escape(item["title"])}</h3>',
                        f'<p>{escape(item["detail"])}</p><p><b>Aceite</b> · {escape(item["acceptance"])}</p>'])
            if item["refs"]:
                out.append('<p class="sub">Vínculos · ' + ", ".join(item["refs"]) + '</p>')
            out.append('</article>')
        for field, label in (("assumptions", "Premissas"), ("risks", "Riscos e pendências")):
            if packet[field]:
                out.append(f'<p><b>{label}</b></p><ul>')
                out.extend(f'<li>{escape(value)}</li>' for value in packet[field])
                out.append('</ul>')
        out.append('</section>')
    for anchor, title, headers, rows in (
        ("matrix", "Matriz de rastreabilidade", ("ID", "Requisito", "Artefatos de projeto", "Testes previstos"), trace(project)),
        ("approvals", "Aprovações", ("Responsável pela entrega", "Aceite do cliente (UTC)", "Parecer técnico", "Observação"), approvals(project)),
    ):
        out.append(f'<section id="{anchor}"><h2>{title}</h2><table><thead><tr>')
        out.extend(f'<th scope="col">{h}</th>' for h in headers)
        out.append('</tr></thead><tbody>')
        for row in rows:
            out.append('<tr>' + ''.join(f'<td>{escape(value)}</td>' for value in row) + '</tr>')
        out.append('</tbody></table></section>')
    return "\n".join([*out, "</main></body></html>"])
