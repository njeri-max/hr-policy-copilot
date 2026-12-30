"use strict";

const $ = (id) => document.getElementById(id);

// All text goes in through textContent, so nothing from a question or answer runs as HTML.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(Boolean));
  return node;
}

async function api(path, options = {}) {
  if (window.localApi) return window.localApi(path, options); // the browser demo has no server
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  if (response.ok) return response.json();
  const body = await response.json().catch(() => ({}));
  const detail = typeof body.detail === "string" ? body.detail : body.detail?.[0]?.msg;
  throw new Error(detail || "Something went wrong. Try again.");
}

const post = (path, body) =>
  api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

const clauseView = (c) =>
  el("div", { className: "clause" },
    el("h3", {}, el("span", { className: "id", textContent: c.id }), c.title),
    el("p", { textContent: c.text }));

/* Sections */
function show() {
  const wanted = location.hash.slice(1);
  const current = document.querySelector(`main > section[id="${CSS.escape(wanted)}"]`) ? wanted : "ask";
  for (const s of document.querySelectorAll("main > section")) s.hidden = s.id !== current;
  for (const a of document.querySelectorAll("nav a")) {
    if (a.hash === `#${current}`) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", show);

/* Ask */
const asked = [];

function answerView(question, a) {
  const person = a.status === "handed_over";
  // Without AI the reply is the clause itself, which is already shown beside it.
  const quoted = !person && a.engine === "offline";
  const heading = quoted ? "This clause looks like the answer"
    : person && (a.engine === "offline" ? "Not sure about this one" : "This one needs a person");
  const left = el("div", {},
    el("p", { className: "asked", textContent: question }),
    heading && el("h2", { textContent: heading }),
    !quoted && el("p", { className: "reply", textContent: a.text }));
  for (const c of a.calculations) {
    left.append(el("div", { className: "calc" },
      el("h3", { textContent: c.title }), el("p", { className: "meta", textContent: c.summary })));
  }
  if (a.contact) {
    left.append(el("p", {}, "Contact: ", el("a", { href: `mailto:${a.contact}`, textContent: a.contact })));
  }
  const label = { ai: "Written by AI from the clauses shown. Check them before you rely on it.", offline: "Quoted from the policy, no AI used.", rules: "" };
  if (!person) left.append(el("p", { className: "meta", textContent: label[a.engine] }));
  const card = el("article", { className: person ? "answer person" : "answer" }, left);
  if (a.citations.length) card.append(el("div", { className: "sources" }, ...a.citations.map(clauseView)));
  return card;
}

$("ask-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  const button = event.target.querySelector("button");
  if (question.length < 3 || button.disabled) return;
  button.disabled = true;
  button.textContent = "Checking…";
  try {
    const answer = await post("api/ask", { question, earlier_questions: asked.slice(-4) });
    // Sensitive questions are not kept, not even to give context to the next one.
    if (answer.engine !== "rules") asked.push(question);
    $("answers").prepend(answerView(question, answer));
    $("question").value = "";
  } catch (error) {
    $("answers").prepend(el("p", { className: "error", textContent: error.message }));
  } finally {
    button.disabled = false;
    button.textContent = "Ask";
  }
});

$("question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("ask-form").requestSubmit();
  }
});

$("examples").addEventListener("click", (event) => {
  if (event.target.tagName !== "BUTTON") return;
  $("question").value = event.target.textContent;
  $("ask-form").requestSubmit();
});

/* Calculators: forms are built from each tool's JSON schema */
const LABELS = {
  start_date: "Date you joined", as_of: "Balance on", days_taken: "Days taken this year",
  days_carried_over: "Days carried over", first_day: "First day away", last_day: "Last day away",
  category: "Type", amount_kes: "Total spent (KES)", units: "Days or nights",
  kilometres: "Kilometres", course_cost_kes: "Course cost (KES)",
  completed_on: "Course completed", leaving_on: "Resignation date",
};

function fieldView(tool, name, spec, required) {
  const id = `${tool}-${name}`;
  let input;
  if (spec.enum) {
    input = el("select", {}, ...spec.enum.map((v) =>
      el("option", { value: v, textContent: v[0].toUpperCase() + v.slice(1) })));
  } else if (spec.format === "date") {
    input = el("input", { type: "date" });
  } else {
    input = el("input", { type: "number", min: spec.minimum ?? 0, step: spec.type === "integer" ? 1 : "any" });
    if (spec.maximum !== undefined) input.max = spec.maximum;
    if (spec.default !== undefined) input.value = spec.default;
  }
  Object.assign(input, { id, name, required });
  return el("div", {}, el("label", { htmlFor: id, textContent: LABELS[name] || name }), input);
}

function calculatorView(tool) {
  const props = tool.schema.properties;
  const result = el("div", { className: "result", ariaLive: "polite" });
  const form = el("form", { className: "calculator" },
    el("h2", { textContent: tool.title }),
    el("p", { className: "meta", textContent: tool.description }),
    el("div", { className: "fields" }, ...Object.entries(props).map(([name, spec]) =>
      fieldView(tool.name, name, spec, (tool.schema.required || []).includes(name)))),
    el("button", { textContent: "Calculate" }), result);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = {};
    for (const [name, value] of new FormData(form)) {
      if (value !== "") values[name] = ["number", "integer"].includes(props[name].type) ? Number(value) : value;
    }
    try {
      const r = await post(`api/calculators/${tool.name}`, values);
      result.replaceChildren(el("p", {}, el("strong", { textContent: r.summary })), ...r.citations.map(clauseView));
    } catch (error) {
      result.replaceChildren(el("p", { className: "error", textContent: error.message }));
    }
  });
  return form;
}

/* Policies */
let policies = [];

function renderPolicies() {
  const q = $("filter").value.trim().toLowerCase();
  const views = policies.map((p) => {
    const clauses = p.clauses.filter((c) => `${c.id} ${c.title} ${c.text}`.toLowerCase().includes(q));
    if (!clauses.length) return null;
    const overdue = p.review_by < new Date().toISOString().slice(0, 10);
    return el("div", { className: "policy" },
      el("h2", { textContent: p.title }),
      el("p", { className: "meta", textContent:
        `Owned by ${p.owner}. In effect from ${p.effective}. Review ${overdue ? "was due" : "due"} ${p.review_by}.` }),
      ...clauses.map(clauseView));
  }).filter(Boolean);
  $("policy-list").replaceChildren(...(views.length ? views : [el("p", { textContent: "No clause contains that text." })]));
}
$("filter").addEventListener("input", renderPolicies);

/* Gaps */
async function showGaps() {
  try {
    const gaps = await api("api/gaps", { headers: { Authorization: `Bearer ${$("token").value}` } });
    if (!gaps.length) {
      $("gap-list").replaceChildren(el("p", { textContent: "No unanswered questions yet." }));
      return;
    }
    const cell = (tag, text) => el(tag, { textContent: text });
    $("gap-list").replaceChildren(el("table", {},
      el("thead", {}, el("tr", {}, cell("th", "Question"), cell("th", "Times asked"), cell("th", "Last asked"))),
      el("tbody", {}, ...gaps.map((g) =>
        el("tr", {}, cell("td", g.question), cell("td", g.count), cell("td", g.last_asked))))));
  } catch (error) {
    $("gap-list").replaceChildren(el("p", { className: "error", textContent: error.message }));
  }
}

$("gaps-form").addEventListener("submit", (event) => {
  event.preventDefault();
  showGaps();
});
if (window.localApi) {
  $("gaps-form").hidden = true; // the list holds only this visitor's own questions
  window.addEventListener("hashchange", () => location.hash === "#gaps" && showGaps());
  if (location.hash === "#gaps") showGaps();
}

async function load(path, target, render) {
  try {
    render(await api(path));
  } catch (error) {
    $(target).replaceChildren(el("p", { className: "error", textContent: error.message }));
  }
}
const PROVIDER_NAMES = {
  openai: "OpenAI", gemini: "Google Gemini", groq: "Groq", mistral: "Mistral",
  openrouter: "OpenRouter", anthropic: "Anthropic",
};
if (!window.localApi) {
  // Tell people before they type that a question may leave this server, and where it goes.
  load("healthz", "ai-notice", ({ provider }) => {
    if (provider === "none") return;
    $("ai-notice").textContent = provider === "ollama"
      ? "An AI model on this server helps answer."
      : `Questions are sent to an AI model through ${PROVIDER_NAMES[provider] || "an outside service"}, so do not include anything private.`;
  });
}
show();
load("api/calculators", "calculator-list", (tools) => $("calculator-list").replaceChildren(...tools.map(calculatorView)));
load("api/policies", "policy-list", (list) => { policies = list; renderPolicies(); });
