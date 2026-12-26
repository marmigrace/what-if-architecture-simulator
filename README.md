<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/what-if-architecture-simulator-dark.svg">
  <img src="assets/readme/what-if-architecture-simulator.svg" width="100%" alt="What-If Architecture Simulator: Security, FinOps and Reliability reviewers argue over a design brief, a Chief Architect writes the verdict, and a person decides. Each finding cites a rule ID that exists in the guardrail file.">
</picture>

# Multi-Agent “What-If” Architecture Simulator

**Status:** Active. An independent project that runs offline in demo mode, with no API key. It supports a design review and does not replace one.

**Who it is for:** architects and engineers who want to test a design brief against security, cost and reliability guardrails before an architecture review, and who want to see where the agents disagree.

**Three AI agents argue about your design brief, so you hear the objections before the review does.**

Paste in a 1-page design brief and set three **What-If levers** (availability, data sensitivity, budget). Three specialist agents (**Security**, **FinOps**, **Reliability**) then debate the design over two rounds, and a **Chief Architect** writes up the result. Flip a lever and re-run to see a **Scenario Diff** against the previous run (or any earlier run you pin as the baseline).

[Why I built this](#why-i-built-this) · [The story](#the-story-a-terrible-brief-meets-three-reviewers) · [Quick start](#quick-start) · [How a simulation runs](#how-a-simulation-runs) · [Scenario Diff](#scenario-diff) · [Project layout](#project-layout) · [Limits](#limits)

## Why I built this

Six months into my first integration job, I was discussing the design with the architects. I learned that a good objection is worth most before anything is built, and least the week after go-live.

This tool raises the awkward questions early, while changing your mind is still cheap.

**What it shows:** architecture review, trade-offs between security, cost and reliability, and AI with rules around it.

## The story: a terrible brief meets three reviewers

The bundled sample, [`samples/brief_payment_api.md`](samples/brief_payment_api.md), is a design brief written to be bad. It puts a payment API on its public hostname with no gateway. It runs the database in a single zone with a public endpoint. It commits the partner's webhook signing secret to the repo "so deployments are simple". Its one strength is that it fits on a page.

Here is what a demo-mode run made of it, with no API key, on the default levers (High availability, Regulated / Financial, Lean / MVP). This is a real, unedited capture.

<img src="assets/readme/demo-verdict.png" width="100%" alt="Screenshot of the app in demo mode after running the Payment Settlement API sample. A red banner reads Needs Major Revision - Unresolved Clashes. Counts below it: 3 Blocker, 7 High, 4 Medium, 0 Low and 5 Clashes, then the start of the executive summary and top trade-offs.">

The three reviewers raised 14 findings. These are word for word from that run:

| Reviewer | Severity | Rule | Finding |
|---|---|---|---|
| Security | Blocker | `SEC-03` | "Secrets (partner API key / webhook secret / SQL password) are hardcoded in configuration committed to source control." |
| Security | Blocker | `SEC-01` | "Data path is reachable from the public internet (public endpoint / public hostname) while handling sensitive data." |
| Reliability | High | `REL-04` | "Partner webhook is processed synchronously with no retries, idempotency or circuit breaker." |
| FinOps | High | `FIN-05` | "Premium / Business Critical database tier chosen without a load model." |

The reviewers also clashed five times, mostly over cost. For example, FinOps questions the Premium database tier, and Security wants to keep auditing and customer-managed keys. The Chief Architect's verdict was **Needs Major Revision - Unresolved Clashes**. Three Blockers force that floor. The last open decision question went to a person: "Who owns remediation of the 3 blocker(s), and by which date before ARB?"

That is the idea. The tool does not approve anything. It lists the objections early, so the human has an argument to settle instead of a surprise.

**Demo mode is not a model.** The run above used keyword and lever rules in `demo.py`, not a language model. It matches words in the brief, so it finds what the rules were written to find. It shows the flow, not the quality of a live model.

## Quick start

Needs Python 3.11 or later. CI tests 3.11 and 3.12.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # optional; without a key the app runs in demo mode
streamlit run app.py
```

Open http://localhost:8501. With no key set, the sidebar shows demo mode and the whole flow runs offline.

The sample brief and default levers are already loaded. Click **Run Architecture Simulation** to repeat the run above.

### LLM configuration (GitHub Models by default)

| Variable | Default | Notes |
|---|---|---|
| `OPENAI_API_KEY` | – | Falls back to `GITHUB_TOKEN`. For GitHub Models, use a PAT with **Models: read** permission. |
| `OPENAI_BASE_URL` | `https://models.github.ai/inference` | Any OpenAI-compatible endpoint (OpenAI: `https://api.openai.com/v1`). |
| `OPENAI_MODEL` | `openai/gpt-4.1` | For OpenAI directly, use `gpt-4.1`. |
| `OPENAI_TEMPERATURE` | `0.2` | |

If neither `OPENAI_API_KEY` nor `GITHUB_TOKEN` is set, the app runs in **demo mode**. Demo mode uses offline keyword and lever rules (`demo.py`), so the whole UI and diff flow work without network access. When a key is set, a sidebar toggle can force demo mode.

> **Heads-up:** many shells, Codespaces and CI runners already export `GITHUB_TOKEN`, so the app may start in live mode without you noticing. The sidebar shows the active model and endpoint. If `models.github.ai` isn't reachable, use **Force demo mode**. To start in demo mode for certain, run `env -u OPENAI_API_KEY -u GITHUB_TOKEN streamlit run app.py`.

### Docker

```bash
docker build -t what-if-sim .
docker run --rm -p 8501:8501 what-if-sim
```

That runs in demo mode. For a live model, create `.env` as above and add `--env-file .env` before the image name.

### Verify

```bash
pip install -r requirements-dev.txt
pytest -q                          # offline test suite, no network needed
python3 scripts/check.py           # local Markdown links, then the same tests
```

The last line of a passing `pytest -q` run reads `N passed`. `scripts/check.py` ends with `All N checks that ran passed`. The CI workflow also boots the app headless and checks its health endpoint. The Docker image is not run in CI.

## How a simulation runs

1. **Round 1, run in parallel (`asyncio.gather`).** Each specialist reviews the brief, the active scenario and its own guardrail file. It returns up to 5 findings, each citing a `rule_id`.
2. **Grounding check.** Each `rule_id` is checked against the IDs parsed from that agent's guardrail file. An unknown ID (or another discipline's ID) is rewritten to `UNGROUNDED_OBSERVATION` and flagged in the UI.
3. **Round 2, run in parallel.** Each agent sees only the *other* agents' Blocker/High findings. If there are none, it sees their Medium findings. If there are no Medium findings either, it skips with "No contested points". It then challenges, concedes or proposes a compromise, with at most 3 responses. Any response that targets the agent itself is discarded.
4. **Synthesis.** The Chief Architect writes the verdict, executive summary, clashes and 2–4 decision questions. Findings are attached **deterministically** from Round 1, so the LLM cannot drop or rewrite them.
5. **Verdict floor.** Any Blocker means the verdict is at least *Needs Major Revision*. Any High means at least *Needs Minor Revision*. A failed agent means the verdict cannot be *Ready for ARB*. The LLM can only make the verdict stricter, never more lenient.

**Failure handling:** if a specialist fails, the run continues without it and the review is marked *incomplete*. If the Chief Architect fails, a deterministic synthesis is used instead.
**Structured output:** each call first tries strict `chat.completions.parse(response_format=Model)`. If that fails, it falls back to `json_object` mode with Pydantic validation and one repair retry.

## Scenario Diff

Findings from two runs are matched by `(agent, rule_id)`, which gives you:

- newly added and resolved blockers
- severity escalations and de-escalations
- added and removed findings
- verdict shifts

`UNGROUNDED_OBSERVATION` findings can't be matched reliably across runs, so they appear in a separate *unmatched* section. Run history lives in `st.session_state`, so refreshing the browser clears it. Use the **Download report** buttons (Markdown / JSON) to keep a result.

## Custom guardrails

In the sidebar, under **📚 Custom guardrails**, you can upload a Markdown file per discipline to replace the built-in rules. Rule IDs matching `ABC-01` are parsed from the file and used for the grounding check.

## Project layout

```text
app.py            Streamlit UI (levers, live per-agent progress, tabs, diff, export)
orchestrator.py   Round 1 / Round 2 / synthesis, grounding, verdict floor
llm.py            OpenAI-compatible backend with strict → json_object → repair fallback
demo.py           Offline demo backend (keyword + lever rules)
models.py         Pydantic contracts
prompts.py        Agent prompts
diffing.py        Scenario diff
report.py         Markdown export
guardrails/       SEC-01..06, FIN-01..06, REL-01..06 (Azure)
samples/          Payment Settlement API (flawed) and HR Policy Portal (lean)
scripts/check.py  Local link check, then the test suite
tests/            pytest suite (no network needed)
```

### Design notes: where the code departs from the original spec

The original spec is not in this repository. These are the known differences:

- The Chief Architect's LLM schema is `ChiefArchitectOutput`. `SimulationResult` is put together by the orchestrator and adds `specialist_findings`, the verdict floor, telemetry and Round 2 responses.
- Limits such as 5 findings and 3 responses are enforced in code after parsing, because strict JSON schemas can't express them.

<p align="center"><img src="assets/readme/obie-and-yuki.png" width="120" alt="Cartoon sticker of two long-haired dachshunds peeking over a laptop that shows a green tick: Yuki, cream with red speckles, on the left and Obie, black and tan, on the right. AI-generated with Gemini."><br><sub>Yuki (left) and Obie (right), reaching a verdict. Obie wants it minuted. Illustration AI-generated with Gemini.</sub></p>

## AI disclosure

This README and its two hero images were drafted with AI assistance (Claude). The dachshund sticker is AI-generated with Gemini. The screenshot is an unedited capture of a real demo-mode run.

## Limits

- The agents are prompted language models. Their findings can be wrong or incomplete. A grounding check only confirms that a cited rule ID exists in the guardrail file. It does not check that the finding is correct.
- The guardrail files are this project's own starting rules, written for Azure-style designs. They are not an approved standard. Replace them with your own through **Custom guardrails**.
- Demo mode uses keyword and lever rules. Its output shows the flow, not the quality of a live model.
- There is no login, no database and no saved history. Run history lives in the browser session, and a refresh clears it. Download the Markdown or JSON report to keep a result.
- Nothing has been validated against a real architecture review board.

## Contributing

Raise an issue first, then open a pull request that closes it. Run `python3 scripts/check.py` before you push. Agents read [AGENTS.md](AGENTS.md). Report security problems as [SECURITY.md](SECURITY.md) describes.

## Licence

No licence file is in this repository, so GitHub shows no licence and all rights are reserved. Ask the owner before reusing the code.
