from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Simc = Annotated[str, Field(pattern=r"^[0-9]{7}$")]
NonEmpty = Annotated[str, Field(min_length=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Mention(Contract):
    text: NonEmpty
    base_name: NonEmpty
    context: str
    administrative_only: bool


class MentionSpan(Mention):
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(gt=0)]

    @model_validator(mode="after")
    def valid_span(self) -> Self:
        if self.end <= self.start:
            raise ValueError("Mention end must exceed start.")
        return self


class Mentions(Contract):
    mentions: list[Mention]


class Selection(Contract):
    mention_index: Annotated[int, Field(ge=0)]
    outcome: Literal["selected", "ambiguous"]
    simc: Simc | None

    @model_validator(mode="after")
    def valid_selection(self) -> Self:
        if (self.outcome == "selected") != (self.simc is not None):
            raise ValueError("Only a selected outcome must have a SIMC.")
        return self


class Selections(Contract):
    selections: list[Selection]


class CodeName(Contract):
    code: NonEmpty
    name: NonEmpty


class Administration(Contract):
    voivodeship: CodeName
    powiat: CodeName
    gmina: CodeName


class Locality(Contract):
    simc: Simc
    name: NonEmpty
    locality_type: CodeName
    administration: Administration

    @property
    def is_city(self) -> bool:
        return self.locality_type.name.casefold() == "miasto"


class Place(Locality):
    mentions: Annotated[list[NonEmpty], Field(min_length=1)]


class Unresolved(Contract):
    mention: NonEmpty
    reason: Literal["ambiguous", "not_found"]
    candidate_simcs: list[Simc]

    @model_validator(mode="after")
    def valid_candidates(self) -> Self:
        if self.reason == "not_found" and self.candidate_simcs:
            raise ValueError("An unmatched mention cannot have candidates.")
        if self.reason == "ambiguous" and len(set(self.candidate_simcs)) < 2:
            raise ValueError("Ambiguity requires at least two candidates.")
        return self


class Result(Contract):
    registry_as_of: Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
    snapshot_id: NonEmpty
    places: list[Place]
    unresolved: list[Unresolved]

    @model_validator(mode="after")
    def unique_cities(self) -> Self:
        if len({place.simc for place in self.places}) != len(self.places):
            raise ValueError("Resolved SIMC IDs must be unique.")
        if any(not place.is_city for place in self.places):
            raise ValueError("Resolved places must be cities.")
        return self
