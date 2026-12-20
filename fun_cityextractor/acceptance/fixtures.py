from pathlib import Path
from typing import Self

from pydantic import Field, ValidationError, model_validator

from city_extractor.contracts import Contract, NonEmpty, Simc, Unresolved
from city_extractor.errors import ConfigurationError
from city_extractor.extract import validate_text
from city_extractor.config import Limits
from city_extractor.registry import Registry, snapshot_identity


class Case(Contract):
    id: NonEmpty
    description: NonEmpty
    text: NonEmpty
    expected_simcs: list[Simc]
    expected_unresolved: list[Unresolved]
    allow_provider_refusal: bool = False
    review_note: NonEmpty

    @model_validator(mode="after")
    def unique_expectations(self) -> Self:
        if len(set(self.expected_simcs)) != len(self.expected_simcs):
            raise ValueError("Expected SIMC IDs must be unique.")
        return self


class Suite(Contract):
    version: NonEmpty
    snapshot_id: NonEmpty
    registry_as_of: NonEmpty
    source_hashes: dict[str, str]
    cases: list[Case] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def consistent_manifest(self) -> Self:
        if set(self.source_hashes) != {"SIMC", "TERC", "WMRODZ"}:
            raise ValueError("The manifest must identify all three registry sources.")
        if self.snapshot_id != snapshot_identity(self.registry_as_of, self.source_hashes):
            raise ValueError("Manifest snapshot identity is inconsistent.")
        ids = [case.id for case in self.cases]
        if len(set(ids)) != len(ids):
            raise ValueError("Case IDs must be unique.")
        return self


def load_suite(path: Path) -> Suite:
    try:
        return Suite.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as error:
        raise ConfigurationError("Cannot load a valid acceptance fixture manifest.") from error


def preflight(suite: Suite, registry: Registry, limits: Limits) -> None:
    if (suite.snapshot_id != registry.metadata["snapshot_id"]
            or suite.registry_as_of != registry.metadata["registry_as_of"]):
        raise ConfigurationError("Acceptance fixtures require their exact pinned registry snapshot.")
    for name, value in suite.source_hashes.items():
        if registry.metadata["sources"][name]["sha256"] != value:
            raise ConfigurationError("Acceptance source provenance does not match the manifest.")
    for case in suite.cases:
        validate_text(case.text, limits)
        if any(not registry.get(simc).is_city for simc in case.expected_simcs):
            raise ConfigurationError("Fixture expects a non-city as a resolved city.")
        for entry in case.expected_unresolved:
            if entry.mention not in case.text:
                raise ConfigurationError("Fixture evidence is absent from its text.")
            for simc in entry.candidate_simcs:
                registry.get(simc)
