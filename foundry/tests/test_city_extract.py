import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from city_extractor.config import Limits
from city_extractor.contracts import Mention, Mentions, Selection, Selections
from city_extractor.errors import BoundError, ModelError
from city_extractor.extract import extract
from city_extractor.registry import Registry
from test_city_registry import fixture_snapshot


def mention(text, value, base=None, administrative_only=False):
    return Mention(
        text=value, base_name=base or value,
        context="", administrative_only=administrative_only,
    )


def selected(index, simc):
    return Selection(mention_index=index, outcome="selected", simc=simc)


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        path = Path(self.directory.name) / "registry.sqlite"
        fixture_snapshot(path)
        self.registry = Registry(path)
        self.addCleanup(self.registry.close)

    def model(self, mentions, selections=()):
        model = Mock()
        model.generate.side_effect = [
            Mentions(mentions=mentions), Selections(selections=list(selections)),
        ]
        return model

    def test_inflected_repeated_city_aggregates_exact_evidence(self):
        text = "W mieście Łodzi. Miasto Łódź."
        model = self.model([
            mention(text, "Łodzi", "Łódź"), mention(text, "Łódź"),
        ], [selected(0, "0957650"), selected(1, "0957650")])
        result = extract(text, self.registry, model)
        self.assertEqual([p.simc for p in result.places], ["0957650"])
        self.assertEqual(set(result.places[0].mentions), {"Łodzi", "Łódź"})
        self.assertEqual(result.unresolved, [])
        self.assertEqual(len(model.generate.call_args_list[1].args[2]["mentions"][0]["candidates"]), 4)

    def test_village_is_resolved_before_city_filter_and_ambiguity_is_retained(self):
        text = "Wieś Łódź w gminie Stęszew."
        model = self.model([mention(text, "Łódź")], [selected(0, "0595016")])
        self.assertEqual(extract(text, self.registry, model).places, [])
        text = "Miejscowość Opole."
        model = self.model([mention(text, "Opole")], [
            Selection(mention_index=0, outcome="ambiguous", simc=None)])
        result = extract(text, self.registry, model)
        self.assertEqual(result.places, [])
        self.assertEqual(result.unresolved[0].reason, "ambiguous")
        self.assertEqual(len(result.unresolved[0].candidate_simcs), 4)

    def test_administration_noncity_and_no_places_do_not_imply_a_city(self):
        text = "Gmina Opole. Wieś Jemna."
        model = self.model([
            mention(text, "Opole", administrative_only=True), mention(text, "Jemna"),
        ])
        result = extract(text, self.registry, model)
        self.assertEqual(result.places, [])
        self.assertEqual(result.unresolved, [])
        self.assertEqual(model.generate.call_count, 1)
        model = self.model([])
        self.assertEqual(extract("Brak nazw.", self.registry, model).places, [])

    def test_unknown_name_and_invalid_evidence_are_distinct(self):
        text = "Miasto Nieistniejące."
        model = self.model([mention(text, "Nieistniejące")])
        result = extract(text, self.registry, model)
        self.assertEqual(result.unresolved[0].reason, "not_found")
        wrong = mention(text, "Nieistniejące").model_copy(update={"text": "Absent"})
        with self.assertRaises(ModelError):
            extract(text, self.registry, self.model([wrong]))

    def test_exact_repetitions_get_distinct_local_spans(self):
        text = "Miasto Opole i miasto Opole."
        model = self.model([mention(text, "Opole"), mention(text, "Opole")],
                           [selected(0, "0965016"), selected(1, "0965016")])
        result = extract(text, self.registry, model)
        self.assertEqual(len(result.places), 1)
        payload = model.generate.call_args_list[1].args[2]
        spans = [entry["mention"] for entry in payload["mentions"]]
        self.assertEqual([span["start"] for span in spans], [7, 22])
        with self.assertRaises(ModelError):
            extract("Miasto Opole.", self.registry,
                    self.model([mention(text, "Opole"), mention(text, "Opole")]))

    def test_resolver_cannot_invent_ids_omit_or_duplicate_decisions(self):
        text = "Miasto Łódź."
        for choices in (
            [], [selected(0, "0965016")],
            [selected(0, "0957650"), selected(0, "0957650")],
            [selected(1, "0957650")],
        ):
            with self.subTest(choices=choices), self.assertRaises(ModelError):
                extract(text, self.registry, self.model([mention(text, "Łódź")], choices))

    def test_document_date_does_not_change_snapshot_classification(self):
        text = "Dokument z 1900 roku. Miasto Łódź."
        result = extract(text, self.registry, self.model(
            [mention(text, "Łódź")], [selected(0, "0957650")]))
        self.assertEqual(result.registry_as_of, "2026-01-01")

    def test_locality_part_is_not_promoted_to_parent_city(self):
        text = "Przysiółek Opole."
        result = extract(text, self.registry, self.model(
            [mention(text, "Opole")], [selected(0, "0007730")]))
        self.assertEqual(result.places, [])
        self.assertEqual(result.unresolved, [])

    def test_bounds_and_lookup_errors_do_not_become_empty_successes(self):
        text = "Miasto Łódź."
        for limits in (Limits(input_characters=1), Limits(candidate_characters=1),
                       Limits(model_calls=1)):
            with self.subTest(limits=limits), self.assertRaises(BoundError):
                extract(text, self.registry, self.model([mention(text, "Łódź")]), limits)
        registry = Mock(metadata=self.registry.metadata)
        registry.search.side_effect = ModelError("Lookup failed")
        with self.assertRaises(ModelError):
            extract(text, registry, self.model([mention(text, "Łódź")]))
