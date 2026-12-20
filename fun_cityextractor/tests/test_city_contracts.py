import unittest

from pydantic import ValidationError

from city_extractor.contracts import MentionSpan, Selection, Unresolved


class ContractTests(unittest.TestCase):
    def test_exact_span_types_and_unknown_fields_are_rejected(self):
        data = dict(
            text="Lodzi", start=0, end=5, base_name="Lodz",
            context="", administrative_only=False,
        )
        MentionSpan(**data)
        for change in ({"start": "0"}, {"end": 0}, {"invented": True}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                MentionSpan(**(data | change))

    def test_selection_preserves_leading_zero_and_rejects_bad_ids(self):
        self.assertEqual(
            Selection(mention_index=0, outcome="selected", simc="0123456").simc,
            "0123456",
        )
        for simc in (1234567, "123456", "abcdefg", None):
            with self.subTest(simc=simc), self.assertRaises(ValidationError):
                Selection(mention_index=0, outcome="selected", simc=simc)
        with self.assertRaises(ValidationError):
            Selection(mention_index=0, outcome="ambiguous", simc="0123456")

    def test_uncertainty_is_consistent_with_candidate_set(self):
        for reason, candidates in (
            ("not_found", ["0123456"]),
            ("ambiguous", []),
            ("ambiguous", ["0123456", "0123456"]),
        ):
            with self.subTest(reason=reason), self.assertRaises(ValidationError):
                Unresolved(mention="Example", reason=reason, candidate_simcs=candidates)
