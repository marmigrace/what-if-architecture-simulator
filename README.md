# Multi-Agent “What-If” Architecture Simulator

**Status:** Active. A personal demo; runs offline in demo mode without an API key.

Paste in a 1-page design brief and set three **What-If levers** (availability, data sensitivity, budget). Three specialist agents (**Security**, **FinOps**, **Reliability**) then debate the design over two rounds, and a **Chief Architect** writes up the result. Flip a lever and re-run to see a **Scenario Diff** against the previous run (or any earlier run you pin as the baseline).

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # optional – without a key the app runs in demo mode
streamlit run app.py
```

Open http://localhost:8501.

### LLM configuration (GitHub Models by default)

| Variable | Default | Notes |
|---|---|---|
| `OPENAI_API_KEY` | – | Falls back to `GITHUB_TOKEN`. For GitHub Models, use a PAT with **Models: read** permission. |
| `OPENAI_BASE_URL` | `https://models.github.ai/inference` | Any OpenAI-compatible endpoint (OpenAI: `https://api.openai.com/v1`). |
| `OPENAI_MODEL` | `openai/gpt-4.1` | For OpenAI directly, use `gpt-4.1`. |
| `OPENAI_TEMPERATURE` | `0.2` | |

If neither `OPENAI_API_KEY` nor `GITHUB_TOKEN` is set, the app runs in **demo mode**. Demo mode uses offline keyword and lever rules (`demo.py`), so the whole UI and diff flow work without network access. When a key is set, a sidebar toggle can force demo mode.

> **Heads-up:** many shells, Codespaces and CI runners already export `GITHUB_TOKEN`, so the app may start in live mode without you noticing. The sidebar shows the active model and endpoint. If `models.github.ai` isn't reachable, use **Force demo mode**.

### Docker

```bash
docker build -t what-if-sim .
docker run --rm -p 8501:8501 --env-file .env what-if-sim
```

### Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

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
tests/            pytest suite (no network needed)
```

### Deviations from the original spec

- The Chief Architect's LLM schema is `ChiefArchitectOutput`. `SimulationResult` is put together by the orchestrator and adds `specialist_findings`, the verdict floor, telemetry and Round 2 responses.
- Limits such as 5 findings and 3 responses are enforced in code after parsing, because strict JSON schemas can't express them.

<p align="center"><img src="assets/readme/obie-and-yuki.png" width="120" alt="Cartoon sticker of two long-haired dachshunds peeking over a laptop that shows a green tick: Yuki, cream with red speckles, on the left and Obie, black and tan, on the right. AI-generated with Gemini."><br><sub>Code review by Yuki (left) and Obie (right). Their approval process is mostly snacks. Illustration AI-generated with Gemini.</sub></p>

## Contributing

Raise an issue first, then open a pull request that closes it. Agents read [AGENTS.md](AGENTS.md). Report security problems as [SECURITY.md](SECURITY.md) describes.

## Licence

No licence has been chosen yet, so all rights are reserved. Ask the owner before reusing the code.
