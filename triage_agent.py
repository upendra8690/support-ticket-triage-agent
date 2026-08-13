#!/usr/bin/env python3
"""
Support Ticket Triage Agent
============================

Takes a batch of support tickets (subject + body) and, for each one:
  1. Classifies it into a category and urgency level using an LLM (Groq).
  2. Computes a confidence score for that classification.
  3. Deterministically routes it to a team based on category/urgency (Python,
     not the LLM -- see README "Design & approach" for why).
  4. Flags low-confidence tickets as "needs_human_review" instead of guessing.

Usage:
    python triage_agent.py --input data/sample_tickets.json --output data/sample_output.json
    python triage_agent.py --mock          # run the full pipeline with no API key / network call

See README.md for full setup instructions.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

# --------------------------------------------------------------------------
# Taxonomy & routing rules (kept as plain Python, not left up to the LLM,
# so routing is deterministic, auditable, and testable without an API key).
# --------------------------------------------------------------------------

CATEGORIES = ["Billing", "Technical", "Account", "Feature Request", "General"]
URGENCY_LEVELS = ["Low", "Medium", "High", "Critical"]

ROUTING_MAP = {
    "Billing": "Billing & Finance",
    "Technical": "Engineering / Product Support",
    "Account": "Customer Success",
    "Feature Request": "Product Team",
    "General": "Tier 1 Support",
}

# Below this confidence, a ticket is routed to human review instead of
# being trusted to the model's classification.
CONFIDENCE_THRESHOLD = 0.6

SYSTEM_PROMPT = f"""You are a support ticket triage assistant for a SaaS company's helpdesk.

Given a support ticket's subject and body, classify it and respond with STRICT JSON only \
-- no prose, no markdown code fences, no explanation outside the JSON object.

Return an object with exactly these fields:
{{
  "category": one of {CATEGORIES},
  "urgency": one of {URGENCY_LEVELS},
  "confidence": a number between 0 and 1 representing how confident you are in this classification,
  "reasoning": a one-sentence explanation of why you chose this category and urgency
}}

Category guidance:
- "Billing": payments, invoices, subscriptions, refunds, pricing.
- "Technical": errors, bugs, crashes, something not working as expected.
- "Account": login, password reset, access/permissions, profile settings.
- "Feature Request": the customer is asking for new functionality that doesn't exist yet.
- "General": anything else -- feedback, questions, unclear intent.

Urgency guidance:
- "Critical": production down, data loss, security issue, customer fully blocked, or major business/financial impact.
- "High": a core feature is broken with no workaround, or a strongly escalating customer.
- "Medium": a real problem but a workaround exists, or a time-sensitive question.
- "Low": general questions, minor issues, feature requests, nothing urgent stated.

Be honest about confidence. If the ticket is vague, ambiguous, or could reasonably fit more
than one category, LOWER your confidence score instead of guessing high confidence.
"""


def load_tickets(path):
    with open(path, "r", encoding="utf-8") as f:
        tickets = json.load(f)
    for i, t in enumerate(tickets):
        if "id" not in t or "subject" not in t or "body" not in t:
            raise ValueError(
                f"Ticket at index {i} is missing one of the required fields: id, subject, body"
            )
    return tickets


def build_user_prompt(ticket):
    return (
        f"Ticket ID: {ticket['id']}\n"
        f"Subject: {ticket['subject']}\n"
        f"Body: {ticket['body']}\n\n"
        "Respond with the JSON object only."
    )


def _validate_classification(data):
    """Fill in safe defaults and clamp values so a slightly malformed model
    response can't crash the pipeline or silently produce garbage."""
    category = data.get("category")
    if category not in CATEGORIES:
        category = "General"
    urgency = data.get("urgency")
    if urgency not in URGENCY_LEVELS:
        urgency = "Medium"
    try:
        confidence = float(data.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))
    reasoning = str(data.get("reasoning", "")).strip() or "No reasoning provided."
    return {
        "category": category,
        "urgency": urgency,
        "confidence": round(confidence, 2),
        "reasoning": reasoning,
    }


def classify_ticket(client, model, ticket, retries=2):
    """Call the LLM and return a validated classification dict.
    Retries once with a corrective message if the model doesn't return valid JSON."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(ticket)},
    ]

    last_error = None
    for attempt in range(retries + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0,
                response_format={"type": "json_object"},
            )
            raw = response.choices[0].message.content
            data = json.loads(raw)
            return _validate_classification(data)
        except json.JSONDecodeError as e:
            last_error = e
            messages.append({"role": "assistant", "content": raw})
            messages.append(
                {
                    "role": "user",
                    "content": "Your previous response was not valid JSON. "
                    "Respond again with ONLY the JSON object, nothing else.",
                }
            )
        except Exception as e:  # rate limits, network errors, etc.
            last_error = e
            time.sleep(2)

    # Every attempt failed -- fail safe rather than crash the whole batch.
    return _validate_classification(
        {
            "category": "General",
            "urgency": "Medium",
            "confidence": 0.0,
            "reasoning": f"Could not get a valid classification from the model "
            f"(last error: {last_error}). Flagged for human review.",
        }
    )


def classify_ticket_mock(ticket):
    """A trivial keyword-based stand-in for the LLM call. Used only with --mock
    to exercise the rest of the pipeline (routing, output, table) with zero
    network calls and no API key -- handy for testing and for a quick demo
    of the plumbing before you have a Groq key."""
    text = (ticket["subject"] + " " + ticket["body"]).lower()
    if any(w in text for w in ["refund", "invoice", "charge", "billing", "price"]):
        category, confidence = "Billing", 0.7
    elif any(w in text for w in ["error", "bug", "crash", "broken", "not working"]):
        category, confidence = "Technical", 0.7
    elif any(w in text for w in ["password", "login", "locked out", "2fa", "access"]):
        category, confidence = "Account", 0.7
    elif any(w in text for w in ["feature", "would be great", "please add", "request"]):
        category, confidence = "Feature Request", 0.6
    else:
        category, confidence = "General", 0.4

    urgency = "Critical" if "urgent" in text or "down" in text else "Medium"
    return _validate_classification(
        {
            "category": category,
            "urgency": urgency,
            "confidence": confidence,
            "reasoning": "[MOCK MODE] keyword match -- not a real model classification.",
        }
    )


def route_ticket(classification):
    """Deterministic routing on top of the LLM's classification."""
    category = classification["category"]
    urgency = classification["urgency"]
    confidence = classification["confidence"]

    team = ROUTING_MAP.get(category, "Tier 1 Support")
    if urgency == "Critical":
        team = f"{team} (ESCALATED)"

    classification["routing_team"] = team
    classification["needs_human_review"] = confidence < CONFIDENCE_THRESHOLD
    return classification


def process_batch(tickets, client=None, model=None, mock=False, sleep_between=0.5):
    results = []
    for i, ticket in enumerate(tickets, 1):
        print(f"[{i}/{len(tickets)}] Classifying {ticket['id']}...", file=sys.stderr)
        if mock:
            classification = classify_ticket_mock(ticket)
        else:
            classification = classify_ticket(client, model, ticket)
            time.sleep(sleep_between)  # be polite to the free-tier rate limit
        classification = route_ticket(classification)
        result = {
            "id": ticket["id"],
            "subject": ticket["subject"],
            **classification,
        }
        results.append(result)
    return results


def save_results(results, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)


def print_summary_table(results):
    headers = ["ID", "Category", "Urgency", "Conf.", "Routed To", "Review?"]
    rows = []
    for r in results:
        rows.append(
            [
                r["id"],
                r["category"],
                r["urgency"],
                f"{r['confidence']:.2f}",
                r["routing_team"],
                "YES" if r["needs_human_review"] else "",
            ]
        )
    widths = [max(len(str(row[i])) for row in ([headers] + rows)) for i in range(len(headers))]
    line = " | ".join(h.ljust(widths[i]) for i, h in enumerate(headers))
    print(line)
    print("-" * len(line))
    for row in rows:
        print(" | ".join(str(c).ljust(widths[i]) for i, c in enumerate(row)))


def main():
    parser = argparse.ArgumentParser(description="Support Ticket Triage Agent")
    parser.add_argument("--input", default="data/sample_tickets.json", help="Path to input tickets JSON")
    parser.add_argument("--output", default="data/sample_output.json", help="Path to write results JSON")
    parser.add_argument("--model", default=None, help="Override the GROQ_MODEL env var")
    parser.add_argument("--limit", type=int, default=None, help="Only process the first N tickets")
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Run the full pipeline with a keyword-based stand-in classifier -- no API key or network needed.",
    )
    args = parser.parse_args()

    tickets = load_tickets(args.input)
    if args.limit:
        tickets = tickets[: args.limit]

    client = None
    model = None
    if not args.mock:
        try:
            from dotenv import load_dotenv
            from groq import Groq
        except ImportError:
            print(
                "Missing dependencies. Run: pip install -r requirements.txt",
                file=sys.stderr,
            )
            sys.exit(1)

        load_dotenv()
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            print(
                "GROQ_API_KEY is not set.\n"
                "Copy .env.example to .env and add your key, or run with --mock to test "
                "the pipeline without a real API key.",
                file=sys.stderr,
            )
            sys.exit(1)

        model = args.model or os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
        client = Groq(api_key=api_key)

    results = process_batch(tickets, client=client, model=model, mock=args.mock)
    save_results(results, args.output)

    print(file=sys.stderr)  # blank line before the table
    print_summary_table(results)
    print(f"\nWrote {len(results)} results to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
