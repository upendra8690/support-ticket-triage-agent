"""
Unit tests for the deterministic parts of the agent (routing, validation,
prompt building, mock classifier). These need no API key and no network --
run them with:

    python -m unittest discover -s tests -v
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import triage_agent as agent


class TestValidateClassification(unittest.TestCase):
    def test_valid_input_passes_through(self):
        result = agent._validate_classification(
            {"category": "Billing", "urgency": "High", "confidence": 0.9, "reasoning": "test"}
        )
        self.assertEqual(result["category"], "Billing")
        self.assertEqual(result["urgency"], "High")
        self.assertEqual(result["confidence"], 0.9)

    def test_unknown_category_falls_back_to_general(self):
        result = agent._validate_classification({"category": "Not A Real Category"})
        self.assertEqual(result["category"], "General")

    def test_confidence_is_clamped_to_0_1(self):
        result = agent._validate_classification({"confidence": 5})
        self.assertEqual(result["confidence"], 1.0)
        result = agent._validate_classification({"confidence": -3})
        self.assertEqual(result["confidence"], 0.0)

    def test_non_numeric_confidence_defaults_to_zero(self):
        result = agent._validate_classification({"confidence": "not a number"})
        self.assertEqual(result["confidence"], 0.0)


class TestRouteTicket(unittest.TestCase):
    def test_routes_to_correct_team(self):
        c = agent._validate_classification(
            {"category": "Technical", "urgency": "Medium", "confidence": 0.8}
        )
        routed = agent.route_ticket(c)
        self.assertEqual(routed["routing_team"], "Engineering / Product Support")
        self.assertFalse(routed["needs_human_review"])

    def test_critical_urgency_is_escalated(self):
        c = agent._validate_classification(
            {"category": "Billing", "urgency": "Critical", "confidence": 0.9}
        )
        routed = agent.route_ticket(c)
        self.assertIn("ESCALATED", routed["routing_team"])

    def test_low_confidence_flags_human_review(self):
        c = agent._validate_classification(
            {"category": "General", "urgency": "Low", "confidence": 0.3}
        )
        routed = agent.route_ticket(c)
        self.assertTrue(routed["needs_human_review"])

    def test_high_confidence_does_not_flag_review(self):
        c = agent._validate_classification(
            {"category": "Account", "urgency": "Low", "confidence": 0.95}
        )
        routed = agent.route_ticket(c)
        self.assertFalse(routed["needs_human_review"])


class TestPromptBuilding(unittest.TestCase):
    def test_prompt_includes_ticket_fields(self):
        ticket = {"id": "t1", "subject": "Subj", "body": "Body text"}
        prompt = agent.build_user_prompt(ticket)
        self.assertIn("t1", prompt)
        self.assertIn("Subj", prompt)
        self.assertIn("Body text", prompt)


class TestLoadTickets(unittest.TestCase):
    def test_loads_sample_data(self):
        path = os.path.join(os.path.dirname(__file__), "..", "data", "sample_tickets.json")
        tickets = agent.load_tickets(path)
        self.assertGreaterEqual(len(tickets), 5)
        for t in tickets:
            self.assertIn("id", t)
            self.assertIn("subject", t)
            self.assertIn("body", t)

    def test_missing_field_raises(self):
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump([{"id": "x", "subject": "no body field"}], f)
            path = f.name
        try:
            with self.assertRaises(ValueError):
                agent.load_tickets(path)
        finally:
            os.unlink(path)


class TestMockClassifier(unittest.TestCase):
    def test_mock_classifier_returns_valid_shape(self):
        ticket = {"id": "t1", "subject": "Refund please", "body": "I was charged twice, please refund."}
        result = agent.classify_ticket_mock(ticket)
        self.assertIn(result["category"], agent.CATEGORIES)
        self.assertIn(result["urgency"], agent.URGENCY_LEVELS)
        self.assertEqual(result["category"], "Billing")


if __name__ == "__main__":
    unittest.main()
