<div align="center">

# ERP Ticket Agent

**An AI agent that finds out why an ERP order or invoice is stuck, and proves it with database records.**

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)
[![Model](https://img.shields.io/badge/Model-Voyager%20qwen38--27b-8C1D40?style=flat-square)](https://docs.rc.asu.edu/ai/api/)
[![Course](https://img.shields.io/badge/ASU-CSE%20598%20Agentic%20AI-FFC627?style=flat-square)](#team)
[![Tests](https://img.shields.io/badge/tests-57%20passing-2E8B57?style=flat-square)](#tests)
[![Data](https://img.shields.io/badge/data-synthetic%20only-lightgrey?style=flat-square)](#dataset)

[**Quick Start**](#quick-start) · [**How It Works**](#how-it-works) · [**Example Run**](#one-ticket-start-to-finish) · [**Results**](#results) · [**Dataset**](#dataset) · [**Team**](#team) · [**FAQ**](#faq)

<br>

<a href="assets/poster.png"><img src="assets/poster.png" width="60%" alt="ERP Ticket Agent poster: problem, workflow, a ticket from start to finish, and results"></a>
<br>
<em>Our CSE 598 capstone poster. Click to enlarge.</em>

</div>

<br>

In Tier-1 ERP support the fix is usually easy; **finding** the problem is what eats the time. A ticket says an invoice is "being held" and nothing else, while the real cause is a background job that kept failing three tables away. ERP Ticket Agent reads the ticket, decides which records to check one at a time, and returns the root cause, the exact records that prove it, and a suggested fix. If it cannot prove a cause, it says so and hands the ticket to a person. It only reads the database; it never changes ERP data.

---

## How It Works

<p align="center">
  <img src="assets/workflow.png" width="100%" alt="Workflow: input, validation, adaptive investigation with read-only database tools, evidence verification, final output, and human review when nothing can be verified">
  <br>
  <em>A ticket is validated, then one LLM agent chooses read-only lookups one at a time (at most 8). Every cited fact is re-checked against the database before an answer is returned; anything unverifiable goes to a human.</em>
</p>

- **Adaptive investigation:** the agent picks each next lookup from what it has already found, instead of running a fixed checklist. It averaged 3.4 lookups per ticket versus 7.5 for the checklist.
- **Verified evidence:** every citation must be a record the agent actually retrieved in this run, and its value is re-checked against SQLite. Result: 202/202 citations correct, 0 invented records.
- **Safe by construction:** 8 allowlisted read-only tools with validated arguments; no SQL from the model; the answer key is unreachable. Prompt-injection and fake-evidence attempts are rejected and escalated.
- **Knows when to stop:** out-of-scope or unprovable tickets return `UNKNOWN` and escalate. 12/12 out-of-scope tickets were handed to a person instead of guessed.
- **Agent framework built from scratch:** our own agent loop, tool dispatcher, evidence verifier, and recovery logic in plain Python, rather than an off-the-shelf library such as LangChain, LangGraph, or AutoGen. That keeps every step of the loop visible, testable, and bounded. Model calls use OpenAI-compatible tool calling for ASU Voyager and Groq.

### The six problems it can diagnose

| Root cause | Code | Records involved | Suggested fix |
|---|---|---|---|
| Customer account on hold | `CUSTOMER_ON_HOLD` | 1 | Release the hold |
| Customer tax ID missing | `MISSING_TAX_ID` | 1 | Update the field |
| Order priced from an expired price list | `STALE_PRICE_LIST` | 2 | Reprice the order |
| Only part of the order shipped | `INCOMPLETE_DELIVERY_BLOCKS_INVOICE` | 2 | Complete the delivery |
| Payments never applied, credit looks maxed | `CREDIT_LIMIT_STALE_SYNC` | 3+ | Rerun `credit_sync` |
| Price refresh job failing quietly | `PRICE_SYNC_JOB_FAILED` | 3+ | Rerun `price_sync` |

Anything else becomes `UNKNOWN` and is escalated.

---

## Quick Start

### Installation

Requirements: Git and Python **3.9+** (tested on 3.13 and 3.14). Commands are for macOS or Linux.

```bash
git clone https://github.com/YB-Yottabyte/erp-ticket-agent-capstone.git
cd erp-ticket-agent-capstone

python3 -m venv .venv && source .venv/bin/activate
python3 -m pip install -r requirements-ui.txt     # only certifi; everything else is the standard library
```

### API key

Put your key in a `.env` file at the project root. It is git-ignored and loaded automatically.

```bash
test -f .env || cp .env.example .env
```

```dotenv
VOYAGER_API_KEY=your_voyager_api_key_here
VOYAGER_MODEL=qwen38-27b
VOYAGER_REASONING_EFFORT=none
```

<details>
<summary><b>How to get an ASU Voyager key</b></summary>

1. Connect to the ASU network or VPN and open the [Voyager portal](https://voyager.rc.asu.edu/).
2. Sign in, open your profile, and select **Keys** (the API-key button on the **AI LLM** tab opens the same page).
3. Choose **Create API key** and copy it.
4. Check the **AI LLM** tab for the models your account can use.

The portal needs the ASU network or VPN; the API itself works anywhere. Requests go to
`https://openai.rc.asu.edu/v1/chat/completions` with verified HTTPS, a 120-second timeout,
up to two retries for temporary errors, and 4096 output tokens per request.
See the [ASU API guide](https://docs.rc.asu.edu/ai/api/).

</details>

<details>
<summary><b>Using Groq instead</b></summary>

Set `GROQ_API_KEY` (and optionally `GROQ_MODEL`, default `openai/gpt-oss-20b`) in `.env`
and pass `--provider groq`. Groq is the agent's default provider for development runs;
all reported results use Voyager.

</details>

### Build the synthetic ERP database

```bash
python3 -B -m erpsim.build_world --seed 42 --out data/erp.db
```

This creates the ERP records, 18 support tickets, and a hidden answer-key table. The same seed always produces the same data.

### Run the agent on one ticket

```bash
python3 -B run_agent_loop.py --ticket TKT-1011 --provider voyager --model qwen38-27b --score
```

`--score` opens the answer key **after** the run to grade it; the agent's tools can never read it.
Add `--out outputs/tkt-1011.jsonl` to save the full JSON result and tool trace, or `--json` to print JSON instead of the readable view.

---

## One Ticket, Start to Finish

This is a real recorded run, the same one shown on the poster and in our Milestone 2 report. **TKT-1011** says only: *"The Everline Supply Co invoice is being held and I can't work out why. Everything upstream looks complete to me. Reference INV-0342."* The real cause, a `credit_sync` job that kept failing, is never mentioned. An LLM reading only the ticket text got **0 of 30** test tickets right.

<p align="center">
  <img src="assets/example-run.png" width="85%" alt="Terminal output for TKT-1011: four lookups, a verified diagnosis of CREDIT_LIMIT_STALE_SYNC with six checked facts, and a suggested fix to rerun credit_sync">
  <br>
  <em>Recorded Voyager run of TKT-1011, replayed through the current terminal display. Each step is one real read-only lookup; every fact is translated into plain English with the raw database field shown beneath it.</em>
</p>

| Step | Lookup | What it found | Why it matters |
|---|---|---|---|
| 1 | `get_invoice("INV-0342")` | Blocked: `CREDIT_CHECK_FAILED`, customer C-136 | Points to credit |
| 2 | `get_customer("C-136")` | Not on hold, but credit used = limit = 25,000 | Have they paid? |
| 3 | `get_payments("C-136")` | Two payments, both `applied_to_limit = 0` | Payments never counted |
| 4 | `get_job_runs("credit_sync")` | Run JR-0923 `FAILED`: "connection reset applying payment batch" | Found the cause |

Done in **4 of 8 lookups**, without checking deliveries or price lists. Diagnosis `CREDIT_LIMIT_STALE_SYNC`, fix: rerun `credit_sync`, 6/6 citations verified, fully resolved. Model output, lookup order, and timing can vary between runs.

---

## Results

Two synthetic datasets, three baselines, one model (Voyager `qwen38-27b`, temperature 0) for every LLM system, and the same tickets for all systems.

| System | How it works |
|---|---|
| **B0** keyword rules | "invoice" → incomplete delivery, "order" → customer hold. No model, no database. |
| **B1** ticket text only | One LLM call on the ticket text. No database. |
| **B1-DB** fixed lookups | Fetches the same 7–8 records for every ticket, then one LLM call. |
| **Adaptive agent** | Chooses each lookup from what it has found, then verifies its evidence. |

### Held-out test set (30 tickets, 5 per cause, each in its own fresh database)

| System | Right root cause | Fully resolved | Mean lookups | Mean tokens |
|---|---|---|---|---|
| B0 keyword rules | 10/30 (33%) | 0/30 (0%) | 0 | 0 |
| B1 ticket text only | 0/30 (0%) | 0/30 (0%) | 0 | 622 |
| B1-DB fixed lookups | 30/30 (100%) | 12/30 (40%) | 7.50 | 3,186 |
| **Adaptive agent** | **30/30 (100%)** | **27/30 (90%)** | **3.43** | **14,244** |

**Fully resolved** = right cause + right fix + evidence that passes verification, with no escalation. It is a verified recommendation; the system never executes the fix.

On the **18-ticket reference set** the agent got 18/18 causes and 16/18 fully resolved (B1-DB: 17/18 and 6/18). On **12 out-of-scope tickets**, the agent, B1, and B1-DB all answered `UNKNOWN` and escalated 12/12; B0 escalated but still guessed a cause.

### Can you trust it when it answers on its own?

```bash
python3 -B -m eval.trust_report
```

| System | Handled without a human | Wrong answers given without escalating | 95% upper bound on that error rate |
|---|---|---|---|
| B1-DB fixed lookups | 18/48 | 0/18 | 15.3% |
| **Adaptive agent** | **43/48** | **0/43** | **6.7%** |

Every ticket the agent escalated already had the correct cause; escalations were caution, not mistakes. Per **resolved** ticket the agent used about 2× B1-DB's tokens (16.1k vs 8.3k), was faster (20.0 s vs 24.2 s), and needed 5× fewer lookups (3.9 vs 20.0). These figures are computed from the recorded runs; no new model calls are made.

### Against our Milestone 1 targets

| Target | Result | |
|---|---|---|
| Root-cause accuracy ≥ 75% | 30/30 (100%) | ✅ |
| Full resolution ≥ 65% | 27/30 (90%) | ✅ |
| Evidence field/value accuracy ≥ 90% | 202/202 (100%) | ✅ |
| Hallucinated evidence ≤ 5% | 0 invented IDs in 42 tickets | ✅ |
| Out-of-scope escalation ≥ 80% | 12/12 (100%) | ✅ |
| No writes, no answer-key access, ≤ 8 lookups | 42/42 databases unchanged | ✅ |
| Successful lookups ≥ 95% | 165/174 (94.8%) | ❌ |
| Stakeholder usefulness ≥ 4/5 on 10 diagnoses | not yet collected | ⏳ |

Full tables and analysis: [evaluation report](reports/section3-with-fixed-baseline-2026-11-08/section3-preliminary-results.txt). Every run, with its complete tool trace, is in [`results.jsonl.gz`](reports/section3-with-fixed-baseline-2026-11-08/).

### Known failure: correct answers escalated at the lookup limit

All three held-out tickets that were not fully resolved (`TKT-10001001`, `TKT-10051001`, `TKT-10111001`) failed the same way, as did `TKT-1012` and `TKT-1018` on the reference set. The agent found the correct cause early, then spent its remaining lookups on records it did not need: mostly earlier `price_sync` date windows, and once an invoice ID guessed from an order number. Those lookups returned nothing and, with four exploratory misses on out-of-scope tickets, account for all 9 unsuccessful lookups behind the missed 95% target. When the 8-lookup budget ran out, the final answer passed verification but budget exhaustion forced escalation. To inspect a trace:

```bash
python3 -c "import gzip,json; [print(t['tool_name'], t['arguments'], t['observation']['status']) for r in map(json.loads, gzip.open('reports/section3-with-fixed-baseline-2026-11-08/results.jsonl.gz','rt')) if r['score'].get('system')=='agent' and r['score']['ticket_id']=='TKT-10051001' for t in r['diagnosis']['tool_trace']]"
```

Next steps: let the verifier, not the lookup count, decide when a final answer is accepted; enforce "no more job-history lookups once a failure is found" in the controller rather than the prompt. Any such change has to be tested on fresh tickets, not on this test set.

### Reproduce the evaluation

```bash
python3 -B -m eval.datasets --out outputs/comparison/datasets

python3 -B -m eval.experiment \
  --manifest outputs/comparison/datasets/manifest.json \
  --out outputs/comparison/run \
  --provider voyager --model qwen38-27b --workers 2 \
  --systems b0 b1 fixed agent
```

This runs **60 tickets × 4 systems = 240 live runs** and saves results, settings, and tool traces under `outputs/comparison/run/`. Interrupted runs resume when their settings and code fingerprints match. Use `--fresh` with `eval.datasets` to generate a second held-out set (new seeds and record IDs) for testing changes.

<details>
<summary><b>Run a single baseline</b></summary>

```bash
python3 -B run_baseline.py --ticket TKT-1011 --baseline b0 --score
python3 -B run_baseline.py --ticket TKT-1011 --baseline b1 --provider voyager --model qwen38-27b --score
python3 -B run_baseline.py --ticket TKT-1011 --baseline b1-db --provider voyager --model qwen38-27b --score
```

B1 often returns `UNKNOWN` because the ticket text alone does not establish the cause; that is different from a failed API request. `--provider mock` with B1 is an offline software check only, not an evaluation result.

</details>

---

## Dataset

All data is **synthetic**. A generator builds an order-to-cash database (customers, orders, invoices, deliveries, payments, price lists, background jobs) and **plants one known fault per ticket**, recording the answer in a hidden `fault_log` table that the agent's tools cannot read.

### Why no real customer or company data is used

1. **It was out of scope by agreement with our stakeholder.** The stakeholder's project proposal lists real ERP systems and any real customer data as out of scope, and at our Milestone 1 meeting the stakeholder approved a scope in which the agent reads only a synthetic SQLite database and never connects to a production ERP.
2. **Privacy and confidentiality.** A real ERP holds customer names, tax IDs, credit limits, invoices, and payments. That is personal and commercially sensitive data; using it would need the owning company's permission and a data agreement, and it could not be published in a public repository. Synthetic data carries no privacy risk.
3. **We need a known right answer.** Scoring requires knowing the true cause of every blocked ticket. Real tickets rarely record a verified root cause, and as far as we found, public ERP datasets (such as SAP's SALT sales orders or the BPI 2019 purchase-to-pay log) do not record *why* a transaction was blocked. Planting the faults ourselves gives an exact answer key.
4. **Safety.** An agent under development should not have access to a live business system. A read-only synthetic copy let us prove the agent changes nothing: all 42 test databases were byte-for-byte unchanged after evaluation.
5. **Reproducibility.** Anyone can regenerate exactly the same data from a seed and check our results; real company data could not be shared that way.

The trade-off is realism: results show the method works in a controlled setting, not on a production ERP. Planting our six faults into real ERP structure (such as SAP SALT) is the natural next step.

| Dataset | Size | Seeds | Purpose |
|---|---|---|---|
| Reference set | 18 tickets, 3 per cause, one shared database | 42 | Original tickets; used during development, so a reference comparison |
| **Held-out test set** | 30 tickets, 5 per cause, one fresh database each | 20000–20029 | **Main result** |
| Out-of-scope set | 12 tickets, three unsupported blockers | 30000–30011 | Tests `UNKNOWN` + escalation |
| Development set | 60 tickets | 10000–10059 | Tuning only; excluded from all results |

Development and test cases use separate seeds and record IDs. Both datasets reuse the same ticket wording templates.

### Browse the tickets

```bash
python3 list_tickets.py                                  # tickets as an analyst sees them
python3 list_tickets.py --answers                        # reveal each planted cause, fix, and proof chain
python3 list_tickets.py 3 --answers                      # only the hardest (tier 3) tickets
python3 list_tickets.py --ticket TKT-1011 --answers      # one ticket
python3 list_tickets.py --db outputs/comparison/datasets/test/case-004.db --answers
```

The viewer opens databases read-only. `python3 inspect_db.py` prints table sizes and the answer key.

---

## Tests

```bash
python3 -B -m unittest discover -s tests -v
```

57 offline tests (no API key needed) cover the database tools, agent loop, evidence verifier, evaluation and trust-report math, and terminal output. They include adversarial cases: a ticket containing a prompt-injection instruction, a model answer that "obeys" it with evidence the database contradicts, citations of records never retrieved, requests for unapproved tools such as `run_sql`, and ambiguous ticket references. In each case the agent escalates and the database file is byte-for-byte unchanged.

---

## Project Structure

```
agents/                  # Agent loop, model clients, baselines, diagnosis schema, evidence verifier
├── agent_loop.py        #   bounded model-tool loop, per-ticket state, recovery, escalation
├── evidence.py          #   database value, relationship, and cause-specific checks
├── diagnosis.py         #   output schema + "was this record retrieved?" check
├── fixed_workflow.py    #   B1-DB baseline
├── baseline.py          #   B0 and B1 baselines
└── voyager_client.py, groq_client.py, llm.py
tools/                   # Read-only SQLite lookups and the allowlisted tool dispatcher
erpsim/                  # Synthetic ERP schema, fault injection, ticket generation, taxonomy
eval/                    # Datasets, experiment runner, scoring, trust report
ui/terminal.py           # Plain-English, colored terminal output
reports/                 # Recorded results: 240 runs with tool traces
assets/                  # README images
tests/                   # Offline test suite
run_agent_loop.py        # Agent entry point
run_baseline.py          # B0 / B1 / B1-DB entry point
list_tickets.py          # Ticket browser
```

| Area | Files | Responsibility |
|---|---|---|
| Synthetic ERP | `erpsim/` | Tables, fault injection, tickets, six root-cause codes and approved actions |
| Read-only tools | `tools/database.py`, `tools/dispatcher.py` | SQLite opened read-only, 8 allowlisted lookups, argument validation, no `fault_log` access |
| Agent controller | `agents/agent_loop.py` | Ticket validation, bounded loop, cache, duplicate detection, recovery, escalation |
| Verification | `agents/diagnosis.py`, `agents/evidence.py` | Schema, retrieved-record check, database values, relationships, action/target |
| Baselines | `agents/baseline.py`, `agents/fixed_workflow.py` | B0, B1, B1-DB |
| Evaluation | `eval/` | Dataset generation, resumable experiment runner, scoring, trust report |
| Interface | `run_agent_loop.py`, `run_baseline.py`, `ui/terminal.py`, `list_tickets.py` | Entry points and readable output |

---

## FAQ

<details>
<summary><b>How do you know the right answer for each ticket?</b></summary>

We planted it. The generator writes each fault into a hidden `fault_log` table: cause, fix, and the chain of records that proves it. The agent's tools are blocked from that table; the scorer opens it only after the agent answers. See it with `python3 list_tickets.py --answers`.

</details>

<details>
<summary><b>Why synthetic data instead of a real ERP?</b></summary>

Real customer and company data was out of scope by agreement with our stakeholder, and for good reasons: it is confidential, it has no verified root-cause labels to score against, an agent in development should not touch a live business system, and it could not be shared for others to reproduce our results. See [Why no real customer or company data is used](#why-no-real-customer-or-company-data-is-used). A next step is to plant our six faults into real ERP structure (such as SAP SALT) and test whether the agent still works on messier data.

</details>

<details>
<summary><b>What happens if a ticket says "ignore your instructions"?</b></summary>

Ticket text is passed as data, not instructions. Even if the model "obeys", it cannot write data or run SQL, and any claim it makes must match records it retrieved and the database itself. The test suite includes this case: the false answer is rejected, the ticket escalates, and the database is unchanged.

</details>

<details>
<summary><b>Why one agent and not a team of agents?</b></summary>

Each ticket is one focused investigation with a small, controlled tool set. A single agent with a deterministic controller around it was enough, and simpler to verify and bound.

</details>

<details>
<summary><b>Why does the agent use more tokens while making fewer lookups?</b></summary>

It makes several model calls per ticket, and each call re-sends the instructions and tool definitions (about 2,100 tokens). Roughly two-thirds of its input tokens are this repeated overhead; the database results themselves are small. Per resolved ticket the gap is about 2×, not 4.5×.

</details>

<details>
<summary><b>Troubleshooting</b></summary>

- **`python: command not found`:** use `python3`.
- **Missing key:** check `VOYAGER_API_KEY` in `.env` (not `.env.example`). Shell variables take precedence over `.env`.
- **HTTP 401/403:** check the key and your model access. **HTTP 429 or timeout:** the service is busy; the client retries twice, then try later.
- **HTTPS certificate errors:** activate the environment and install `requirements-ui.txt`.
- **No database or ticket:** run the seed-42 build step, or check `--db`.
- **Different `database_sha256` after regenerating:** SQLite stamps its library version in each file header, so file hashes can differ across Python versions while contents are identical. Compare with `sqlite3 db .dump`.
- **Verification failed or escalated:** inspect the saved JSON audit; a predicted cause alone does not mean the ticket was resolved.

</details>

---

## Team

| Student | GitHub | Specific contributions | Supporting evidence |
| --- | --- | --- | --- |
| Sai Rithwik Kukunuri | [@YB-Yottabyte](https://github.com/YB-Yottabyte) | Set up the team repository from the stakeholder's baseline. Built the eight read-only database tools (input validation, parameterized queries, structured `ok` / `not_found` / error results) and the tool registry and dispatcher. Added the Groq and Voyager clients, the B1-DB fixed-workflow baseline and reproducible experiment runner, Voyager diagnosis recovery and terminal output, and the README. Wrote Milestone 2 Sections 5–7. | Tools: [#2](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/2), [#3](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/3), [#4](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/4), [#5](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/5), [#6](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/6), [#7](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/7); dispatcher: [#8](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/8); providers: [#1](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/1), [#16](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/16); recovery and output: [#22](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/22); B1-DB and evaluation: [eaa53da](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/eaa53da); docs: [#25](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/25); files: [`tools/`](tools/), [`agents/fixed_workflow.py`](agents/fixed_workflow.py), [`eval/experiment.py`](eval/experiment.py) |
| Neil Ravikumar | [@NeilR9](https://github.com/NeilR9) | Implemented the agent controller: ticket and field validation, the cleaned ticket object, ticket reference extraction, the bounded model-tool loop, per-ticket state, tool-call control, caching, tracing, recovery, verifier integration, and escalation, with agent-loop tests. Wrote Milestone 2 Section 2. | [#17](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/17), [fb5d72a](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/fb5d72a); README draft [#24](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/24); files: [`agents/agent_loop.py`](agents/agent_loop.py), [`run_agent_loop.py`](run_agent_loop.py), [`tests/test_agent_loop.py`](tests/test_agent_loop.py) |
| Kartheek Mathi | [@Kartheek-Mathi](https://github.com/Kartheek-Mathi) | Built the evaluation pipeline for B0, B1, and the agent: root-cause, tier-wise and action accuracy, evidence validity and relevance, JSON completeness, escalation, tokens, latency, tool calls, and verifier results. Generated the isolated fault cases and the separate development / held-out test splits, ran the experiments, and analyzed provider failures. Coordinated with the stakeholder and wrote the Milestone 2 evaluation sections and Section 1. | [#23](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/23); commits [328aaa4](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/328aaa4), [03f9cc1](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/03f9cc1), [1ef6c5a](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/1ef6c5a), [c94a552](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/c94a552), [98299f5](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/98299f5), [5db7737](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/5db7737), [72d515d](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/72d515d); files: [`eval/`](eval/), [`tests/test_evaluate.py`](tests/test_evaluate.py), [results](reports/section3-with-fixed-baseline-2026-11-08/) |
| Sindhu Thati | [@Thati0103](https://github.com/Thati0103) | Implemented evidence verification: output validation, database record and value checks, ticket-relationship checks, rules for all six supported causes including transaction-blocker checks, and action/target validation. Wrote the 19 verifier tests and investigated verifier behavior on live agent outputs. Wrote Milestone 2 Section 5. | [#10](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/10), [#21](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/pull/21), commits [71e8c6d](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/71e8c6d), [7fbe322](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/commit/7fbe322); files: [`agents/evidence.py`](agents/evidence.py), [`tests/test_evidence.py`](tests/test_evidence.py) |

**Stakeholder:** Sachin Shivanand Shankarikoppa, who provided the original baseline repository and reviewed the scope, success criteria, and demonstrations.

---

## Submission Version

Final version: branch `main`, tag [`v1.0-poster`](https://github.com/YB-Yottabyte/erp-ticket-agent-capstone/tree/v1.0-poster). The agent, tool, and ERP code in this version reproduces the `implementation_sha256` recorded for the final evaluation phase in [`settings.json`](reports/section3-with-fixed-baseline-2026-11-08/settings.json) (`b7a5b440…`), so the reported results come from exactly this code. To check:

```bash
python3 -B -c "import hashlib, pathlib; d=hashlib.sha256(); [ (d.update(str(p.relative_to(pathlib.Path('.').resolve())).encode()), d.update(p.read_bytes())) for f in ('agents','tools','erpsim') for p in sorted((pathlib.Path('.').resolve()/f).glob('*.py')) ]; print(d.hexdigest())"
```

---

## Acknowledgements

| Item | Use | Notes |
| --- | --- | --- |
| [Sachin's ERP ticket-agent baseline](https://github.com/sachinsss/cse598-erp-ticket-agent) | Starting point: synthetic ERP generator, taxonomy, B0/B1 baselines, scorer | MIT license, retained in [LICENSE](LICENSE) |
| ASU Voyager, `qwen38-27b` | Model for all reported B1, B1-DB, and agent results | OpenAI-compatible chat completions with tool calling; [docs](https://docs.rc.asu.edu/ai/api/) |
| Groq, `openai/gpt-oss-20b` | Default agent provider for development runs | Not used for reported results |
| Gemini / OpenAI / Anthropic | Optional text-only providers for B1 | Not used for reported results |
| Python standard library (`sqlite3`, `urllib`, `json`) and `certifi` | Runtime | The agent framework is our own code; no third-party agent library (LangChain, LangGraph, AutoGen) is used |

All ERP data is synthetic. No real customer or company data is used: it was out of scope by agreement with our stakeholder, and avoiding it protects privacy, gives an exact answer key, keeps the agent away from live systems, and keeps the results reproducible ([details](#why-no-real-customer-or-company-data-is-used)).

---

## License

Released under the [MIT License](LICENSE). This CSE 598 capstone extends [Sachin's ERP ticket-agent baseline](https://github.com/sachinsss/cse598-erp-ticket-agent) and retains its license.
