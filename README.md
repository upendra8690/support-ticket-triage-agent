# 🎫 Support Ticket Triage Agent

<p align="center">
  <img src="assets/banner.svg" alt="Support Ticket Triage Agent" width="100%"/>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.9%2B-3776AB?style=for-the-badge&logo=python&logoColor=white&labelColor=1e1e2e" alt="Python"/>
  <img src="https://img.shields.io/badge/LLM-Groq-F55036?style=for-the-badge&labelColor=1e1e2e" alt="Groq"/>
  <img src="https://img.shields.io/badge/tests-12%20passing-22c55e?style=for-the-badge&labelColor=1e1e2e" alt="Tests"/>
  <img src="https://img.shields.io/badge/license-MIT-22c55e?style=for-the-badge&labelColor=1e1e2e" alt="License"/>
  <img src="https://img.shields.io/badge/status-working-22c55e?style=for-the-badge&labelColor=1e1e2e" alt="Status"/>
</p>

<p align="center">
  <b>My agent takes</b> a batch of support tickets (subject + body) <b>and produces</b> a category,
  an urgency level, a confidence score, and a routing decision for each one — flagging any
  ticket it isn't confident about for human review instead of guessing.
</p>

<p align="center">
  Built for the Rooman Technologies 24-Hour AI Agent Challenge (Junior AI Research Associate).
</p>

---

## ✨ Highlights

- **Deterministic, auditable routing.** The LLM only classifies; plain Python decides where a
  ticket goes. Business rules stay readable and testable without touching a prompt.
- **Confidence-gated, not silently guessed.** Low-confidence classifications are flagged for
  human review instead of being routed as if the model were sure.
- **Fails safe.** Malformed model output gets one corrective retry, then degrades to a safe
  default instead of crashing the whole batch.
- **Fully testable with zero API key.** 12 unit tests cover routing, validation, and a mock
  classifier — none of them touch the network.
- **`--mock` mode** exercises the entire pipeline (load → classify → route → save → print)
  with no API key and no network call, for instant sanity-checking.

---

## 🚀 Quick start

**1. Clone and enter the project**

```bash
git clone <your-repo-url>
cd support-ticket-triage-agent
```

**2. Install dependencies**

macOS / Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**3. Get a free Groq API key**

Sign up (no credit card required) at [console.groq.com/keys](https://console.groq.com/keys)
and create a key.

**4. Configure your key**

```bash
cp .env.example .env
```

Open `.env` and paste your key in place of `your_groq_api_key_here`. (`.env` is
git-ignored — only `.env.example`, which never holds a real key, gets committed.)

**5. Run it**

```bash
python triage_agent.py
```

This reads `data/sample_tickets.json`, classifies and routes each ticket, prints a summary
table, and writes full results to `data/sample_output.json`.

Don't have a key yet, or just want to see the pipeline run? Try:

```bash
python triage_agent.py --mock
```

This swaps the LLM call for a trivial keyword-based stand-in classifier so you can see the
whole pipeline work with **no API key and no network call**. It is clearly labeled
`[MOCK MODE]` in its output and is not a substitute for a real run.

---

## ⚙️ Usage

```
python triage_agent.py [--input PATH] [--output PATH] [--model NAME] [--limit N] [--mock]
```

| Flag       | Default                     | Description                                             |
|------------|------------------------------|-----------------------------------------------------------|
| `--input`  | `data/sample_tickets.json`  | JSON file: a list of `{id, subject, body}` objects        |
| `--output` | `data/sample_output.json`   | Where to write the JSON results                           |
| `--model`  | `$GROQ_MODEL` env var        | Override the Groq model for this run                      |
| `--limit`  | (all)                        | Only process the first N tickets — handy while testing     |
| `--mock`   | off                           | Skip the LLM entirely; use a keyword stand-in (see above)  |

### Run the tests

No API key needed — these only test the deterministic logic (routing, validation, prompt
building) and the mock classifier:

```bash
python -m unittest discover -s tests -v
```

---

## 🧭 How it works

```mermaid
flowchart LR
    A[Support ticket] --> B[Groq LLM classifies]
    B --> C{Confidence >= 0.6?}
    C -->|Yes| D[Route to team]
    C -->|No| E[Flag for human review]
    D --> F[(sample_output.json)]
    E --> F
```

## 🧠 Design & approach

**Classification taxonomy.** Five categories (`Billing`, `Technical`, `Account`,
`Feature Request`, `General`) and four urgency levels (`Low`, `Medium`, `High`, `Critical`).
Both are defined with explicit guidance in the system prompt so the model isn't guessing
what each label means — see `SYSTEM_PROMPT` in `triage_agent.py`.

**The LLM classifies; plain Python routes.** The model's only job is to read the ticket and
return `{category, urgency, confidence, reasoning}` as JSON (using Groq's `json_object`
response format, `temperature=0` for consistency). Turning that into a routing decision —
which team, whether to escalate, whether to flag for review — is deterministic Python code
(`route_ticket()`). This was a deliberate tradeoff: keeping business rules like "Critical
tickets get escalated" or "anything under the confidence threshold goes to a human" in
plain, testable code makes them auditable and changeable without touching a prompt, and it
means that part of the system can be unit-tested with zero API calls (see `tests/`).

**Confidence-gated human review, not silent best-guessing.** Every classification carries a
model-reported confidence (0–1). Anything below `CONFIDENCE_THRESHOLD = 0.6` is marked
`needs_human_review: true` rather than routed as if the model were sure. The brief for this
agent explicitly asks for "unsure" cases to be flagged, and a triage system that confidently
mis-routes an ambiguous ticket is worse than one that admits uncertainty.

**Fail-safe, not fail-crash.** If the model returns malformed JSON, `classify_ticket()`
retries once with a corrective message; if that still fails (or the API errors), the ticket
gets a safe default classification (`General` / `Medium` / confidence `0.0`) and is
automatically flagged for human review, and the batch keeps going instead of crashing on one
bad ticket.

---

## 📊 Sample input / output

- Input: [`data/sample_tickets.json`](data/sample_tickets.json) — 11 tickets, deliberately
  spanning all five categories, all four urgency levels, and a few genuinely ambiguous ones
  (e.g. `ticket-010` and `ticket-011`, which touch more than one category at once — a good
  test of whether the model's confidence reflects real uncertainty).
- Output: [`data/sample_output.json`](data/sample_output.json) — generated by actually
  running `python triage_agent.py` with a real Groq key. Regenerate it any time with the
  command above. This is the real console output from an actual run:

```
ID         | Category        | Urgency  | Conf. | Routed To
------------------------------------------------------------------------------------------
ticket-001 | Billing         | High     | 0.95  | Billing & Finance
ticket-002 | Technical       | Critical | 0.99  | Engineering / Product Support (ESCALATED)
ticket-003 | Account         | Medium   | 0.90  | Customer Success
ticket-004 | Feature Request | Low      | 0.90  | Product Team
ticket-005 | General         | Low      | 0.80  | Tier 1 Support
ticket-006 | Technical       | Medium   | 0.90  | Engineering / Product Support
ticket-007 | Billing         | Low      | 0.90  | Billing & Finance
ticket-008 | Account         | Critical | 0.95  | Customer Success (ESCALATED)
ticket-009 | Feature Request | Low      | 0.90  | Product Team
ticket-010 | General         | Medium   | 0.60  | Tier 1 Support
ticket-011 | Technical       | Medium   | 0.80  | Engineering / Product Support
```

Note on `ticket-010`/`ticket-011`: both were written to be genuinely ambiguous (a vague
complaint, and a ticket spanning billing/technical/account), but the model still resolved
them with 0.60-0.80 confidence rather than dropping below the 0.6 human-review threshold —
see the tradeoffs section below for what that suggests about calibration.

---

## ⚖️ Tradeoffs & what I'd improve with more time

- **Confidence calibration.** The model's confidence score is self-reported, not
  statistically calibrated, and in practice it rarely drops below ~0.6 even on tickets I
  wrote to be genuinely ambiguous. With more time I'd validate it against a hand-labeled test
  set and either raise the threshold or calibrate confidence properly (e.g. temperature/
  logprob-based methods) so it reflects real uncertainty rather than the model's tendency to
  commit to an answer.
- **Few-shot examples.** The prompt is instruction-only (zero-shot). Adding a handful of
  labeled example tickets in the system prompt would likely improve both accuracy and
  confidence calibration on edge cases.
- **Sequential API calls.** Tickets are processed one at a time with a short delay to stay
  polite to the free-tier rate limit. For larger batches I'd batch multiple tickets per
  request or parallelize with a semaphore-limited worker pool.
- **Fixed taxonomy.** Categories and routing teams are hardcoded. A production version would
  load these from config (or the real ticketing system's own team list) instead of Python
  constants.
- **No persistence layer.** Results are written to a JSON file, not a database. For a real
  deployment I'd add SQLite (or hook directly into a ticketing system's API, e.g. Zendesk or
  Intercom, instead of a standalone script).
- **English-only.** The prompt and guidance assume English-language tickets.
- **A real illustration of why this uses an LLM and not keyword rules:** the `--mock`
  classifier is intentionally naive (substring matching), and it mis-fires on `ticket-004`
  — "Not **urgent** at all, just a suggestion" gets flagged Critical because it contains the
  substring "urgent". The real Groq run classified the same ticket correctly as Low urgency,
  which is exactly the negation-handling naive keyword matching can't do.

## ⚠️ Limitations

- Classification quality depends entirely on the underlying model; it has not been evaluated
  against a large labeled dataset, only spot-checked against the 11 sample tickets.
- `--mock` mode exists purely for pipeline testing without a key — it is not a real
  classifier and its output should never be treated as a genuine sample.
- No retry/backoff beyond a fixed short sleep; a sustained rate-limit or outage would slow
  or fail a run rather than gracefully backing off.

---

## 📁 Project structure

```
support-ticket-triage-agent/
├── triage_agent.py          # main script: load → classify → route → save → print
├── requirements.txt
├── .env.example
├── assets/
│   └── banner.svg
├── data/
│   ├── sample_tickets.json  # 11 sample input tickets
│   └── sample_output.json   # generated by running the agent (see Quick start)
├── tests/
│   └── test_agent.py        # unit tests for routing/validation/mock logic (no API key needed)
└── README.md
```

---

## 🙏 Acknowledgements

- [Groq](https://groq.com/) — free, fast LLM inference that made same-day iteration possible.
- Rooman Technologies — for the 24-Hour AI Agent Challenge this was built for.

## 👤 Author

<p align="center">
<b>Mopuru Upendra Reddy</b><br/><br/>
<a href="https://github.com/upendra8690"><img src="https://img.shields.io/badge/GitHub-upendra8690-181717?style=for-the-badge&logo=github&logoColor=white" alt="GitHub"/></a>
<a href="https://www.linkedin.com/in/mopuru-upendra-reddy-374048303"><img src="https://img.shields.io/badge/LinkedIn-Connect-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white" alt="LinkedIn"/></a>
<a href="https://sites.google.com/view/mopuru-upendra-reddy"><img src="https://img.shields.io/badge/Portfolio-Website-1e1e2e?style=for-the-badge&logoColor=white" alt="Portfolio"/></a>
<a href="mailto:upendra8680@gmail.com"><img src="https://img.shields.io/badge/Email-Contact-D14836?style=for-the-badge&logo=gmail&logoColor=white" alt="Email"/></a>
</p>
