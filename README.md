# HR Policy Copilot

[![CI](https://github.com/njeri-max/hr-policy-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/njeri-max/hr-policy-copilot/actions/workflows/ci.yml)

Lightweight HR policy Q&A assistant - RAG + tool invocation, built to prove a product pattern, not a demo.

**[Try it in your browser](https://njeri-max.github.io/hr-policy-copilot/)**. No sign-up, and your questions stay on your device. This version quotes policy without AI.

**[Try the AI version](https://hr-policy-copilot.onrender.com)**. It writes answers and does the sums. It can take a minute to wake up, and your questions are sent to Groq, so leave out anything private.

[![Two questions answered by the app: paternity leave with its policy clause, and a hotel bill with the amount paid back](docs/demo.gif)](https://njeri-max.github.io/hr-policy-copilot/demo.mp4)

**[Watch the full demo](https://njeri-max.github.io/hr-policy-copilot/demo.mp4)** (80 seconds, captions, no sound).

The pattern is **cite, calculate, or hand over**. An HR assistant that guesses is worse than none, so every answer does one of three things:

- **Cites** the numbered policy clause it came from, shown next to the answer.
- **Calculates** with tested code that uses the numbers written in the policy.
- **Hands over** to a person when no clause covers the question. Those questions become a list of policy gaps for HR.

Harassment, fraud, self-harm and similar topics skip the AI completely. They go straight to a person and are never saved.

## Run it

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/) and make.

```bash
make setup
make run      # http://127.0.0.1:8000
```

This works without an API key: the app finds the best clause and quotes it word for word.

## Add an AI model

With a model, the app understands questions asked in everyday words, writes a short answer and picks the right calculator. Use any model that supports tool calling. Copy [.env.example](.env.example) to `.env` and set three values:

```bash
LLM_PROVIDER=gemini
LLM_MODEL=       # a model name from your provider
LLM_API_KEY=
```

| `LLM_PROVIDER` | Notes |
|---|---|
| `openai`, `gemini`, `groq`, `mistral`, `openrouter`, `anthropic` | Need a key from that provider |
| `ollama` | Runs on your own computer. Free, needs no key, and questions stay with you |
| `custom` | Any other OpenAI-compatible service. Also set `LLM_BASE_URL` |

Every model goes through the same checks, so switching provider does not change the rules. Quality does change. In a short trial, a very small local model (`qwen3:1.7b`) answered simple questions but picked the maternity clause for a father's question, so score your model before you rely on it.

## How an answer is checked

1. Rules catch sensitive topics before any search or model call.
2. The model gets the best-matching clauses. It can search for more or call a calculator, and is told never to do the sums itself.
3. Code checks the draft. Every cited clause must have been looked up for this question, and every number written in digits must appear in a clause, a calculator result or the question.
4. A draft that fails gets up to two corrections. If it still fails, or the model is unavailable, the app falls back to quoting the policy.

The check catches invented clauses and numbers. It cannot catch every misreading of a real clause, which is why the clause is always shown.

Policy text and code cannot drift apart. Each number a calculator uses is declared in the policy file next to its clause, and the app will not start if the two disagree.

## Answer quality

`make eval` scores 60 questions, plus 5 calculations when a model is used, and CI fails if a score drops below its gate. Without AI:

| | Keyword search (default) | With embeddings |
|---|---|---|
| Right clause in the top 4 | 80% | 90% |
| Answered with the right clause | 46% | 63% |
| Declined when no clause applies | 85% | 85% |
| Answered with a wrong clause | 6% | 11% |
| Sensitive questions sent to a person | 100% | 100% |

Without AI the app is cautious: when unsure, it shows the closest clauses and a contact. Embeddings find more but also make more mistakes. Turn them on with `make setup-semantic` and `RETRIEVER=hybrid`.

AI scores depend on the model. Measure yours before you rely on it, with `.venv/bin/python -m evals.run --engine ai` or the **Live eval** workflow. Hosted models may charge for the run.

## Before using this for real

- **Replace the sample policies.** Acacia Works is fictional, and its rules are not legal advice.
- **Put it behind your sign-in.** The app has no employee login. It only has a rate limit and a token for the gaps report.
- **Check data handling.** With a hosted model, questions are sent to that provider, so read its data retention and training terms. The gap log removes emails, links and phone numbers, but cannot recognise names. It deletes entries after 90 days.
- **Review the sensitive-topic rules** in [app/safety.py](app/safety.py) with HR. They match English words only and will miss some phrasings.

## Put it online

**Browser demo, free.** The [live demo](https://njeri-max.github.io/hr-policy-copilot/) is this same Python code running in the visitor's browser on GitHub Pages. It has no server and no AI. In a fork, set **Settings > Pages > Source** to **GitHub Actions**, then push to `main`. Preview it with `make demo`.

**Full app with AI.** GitHub Pages cannot run a server or keep a key secret, so this version needs a host.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/njeri-max/hr-policy-copilot)

Render asks for the three model settings. Its free plan sleeps after 15 minutes without visitors, takes about a minute to wake, and loses the gap log when it sleeps.

**Anywhere else that runs containers:**

```bash
make docker
docker run -p 8000:8000 -v gaps:/data --env-file .env hr-policy-copilot
```

Anyone who can open a public app can spend your model credit. `DAILY_AI_LIMIT` caps questions per day, but the count restarts with the app, so also set a spending limit with your provider. Run a single process, because limits are held in memory. Behind a proxy, set `FORWARDED_ALLOW_IPS` to its address so that the per-visitor limit works.

## Where things are

| Path | What it does |
|---|---|
| `data/policies/` | The policies, and the numbers calculators use |
| `app/policies.py`, `app/rag.py` | Loading and searching clauses |
| `app/tools.py` | Calculators |
| `app/safety.py`, `app/assistant.py` | Sensitive topics, answering and checking |
| `app/models.py` | Connecting AI models |
| `app/gaps.py` | The policy gap log |
| `evals/` | Questions, scoring and gates |
| `frontend/` | The web page, with no build step |
| `browser_demo/`, `app/browser.py` | The browser demo |

See [CONTRIBUTING.md](CONTRIBUTING.md) to change a policy, a question or a calculator. [MIT licensed](LICENSE).
