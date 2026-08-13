# Support Ticket Triage Agent

**My agent takes** a batch of support tickets (subject + body) **and produces** a category,
an urgency level, a confidence score, and a routing decision for each one — flagging any
ticket it isn't confident about for human review instead of guessing.

Built for the Rooman Technologies 24-Hour AI Agent Challenge (Junior AI Research Associate).

---

## Quick start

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

Open `.env` and paste your key in place of `your_groq_api_key_here`.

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
whole pipeline (loading → classifying → routing → saving → printing) work with **no API key
and no network call**. It is clearly labeled `[MOCK MODE]` in its output and is not a
substitute for a real run.

---

## Usage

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

## Design & approach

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

## Sample input / output

- Input: [`data/sample_tickets.json`](data/sample_tickets.json) — 10 tickets, deliberately
  spanning all five categories, all four urgency levels, and a few genuinely ambiguous ones
  (e.g. `ticket-010` is a vague complaint with no clear category — a good test of whether the
  model lowers its confidence instead of guessing).
- Output: [`data/sample_output.json`](data/sample_output.json) — generated by running
  `python triage_agent.py` with a real Groq key. Regenerate it any time with the command
  above; the console also prints a summary table like:

```
ID         | Category   | Urgency  | Conf. | Routed To                      | Review?
----------------------------------------------------------------------------------------
ticket-001 | Billing    | Critical | 0.95  | Billing & Finance (ESCALATED)  |
ticket-010 | General    | Low      | 0.35  | Tier 1 Support                 | YES
```

---

## Tradeoffs & what I'd improve with more time

- **Confidence calibration.** The model's confidence score is self-reported, not
  statistically calibrated. With more time I'd validate it against a hand-labeled test set
  and adjust the threshold (or calibrate with temperature/logprob-based methods) so "0.6"
  actually means what it claims to mean.
- **Few-shot examples.** The prompt is instruction-only (zero-shot). Adding a handful of
  labeled example tickets in the system prompt would likely improve consistency on edge
  cases like `ticket-009` (a feature request phrased as a technical complaint).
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
  substring "urgent". That's exactly the negation-blindness naive keyword matching suffers
  from, and exactly what the LLM's contextual understanding is there to fix.

## Limitations

- Classification quality depends entirely on the underlying model; it has not been evaluated
  against a large labeled dataset, only spot-checked against the 10 sample tickets.
- `--mock` mode exists purely for pipeline testing without a key — it is not a real
  classifier and its output should never be treated as a genuine sample.
- No retry/backoff beyond a fixed short sleep; a sustained rate-limit or outage would slow
  or fail a run rather than gracefully backing off.

---

## Project structure

```
support-ticket-triage-agent/
├── triage_agent.py          # main script: load → classify → route → save → print
├── requirements.txt
├── .env.example
├── data/
│   ├── sample_tickets.json  # 10 sample input tickets
│   └── sample_output.json   # generated by running the agent (see Quick start)
├── tests/
│   └── test_agent.py        # unit tests for routing/validation/mock logic (no API key needed)
└── README.md
```
#   s u p p o r t - t i c k e t - t r i a g e - a g e n t  
 