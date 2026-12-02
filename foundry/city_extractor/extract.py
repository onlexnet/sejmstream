import json
from typing import Protocol

from city_extractor.config import Limits
from city_extractor.contracts import (
    Contract, Locality, Mentions, MentionSpan, Place, Result, Selections, Unresolved,
)
from city_extractor.errors import BoundError, ConfigurationError, ModelError
from city_extractor.registry import Registry


class Model(Protocol):
    def generate[T: Contract](self, schema: type[T], stage: str, payload: dict) -> T: ...


def validate_text(text: str, limits: Limits) -> None:
    if not text.strip():
        raise ConfigurationError("Supply non-empty document text.")
    if len(text) > limits.input_characters:
        raise BoundError("Document exceeds the input character limit; it was not truncated.")


def validate_result(result: Result, text: str, registry: Registry) -> None:
    if (result.snapshot_id != registry.metadata["snapshot_id"]
            or result.registry_as_of != registry.metadata["registry_as_of"]):
        raise ModelError("Result does not identify the selected snapshot.")
    for place in result.places:
        official = registry.get(place.simc)
        if not official.is_city or place.model_dump(exclude={"mentions"}) != official.model_dump():
            raise ModelError("Result fields do not match an official city record.")
        if any(not mention or mention not in text for mention in place.mentions):
            raise ModelError("Result evidence is absent from the source document.")
    for entry in result.unresolved:
        if entry.mention not in text:
            raise ModelError("Unresolved evidence is absent from the source document.")
        for simc in entry.candidate_simcs:
            registry.get(simc)


def extract(text: str, registry: Registry, model: Model, limits: Limits = Limits()) -> Result:
    validate_text(text, limits)
    extracted = model.generate(Mentions, "mentions", {"document": text}).mentions
    mentions = []
    cursor = 0
    for mention in extracted:
        start = text.find(mention.text, cursor)
        if start < 0:
            raise ModelError("Mention evidence is absent or not in document order.")
        cursor = start + len(mention.text)
        mentions.append(MentionSpan(**mention.model_dump(), start=start, end=cursor))
    unresolved = []
    pending: dict[int, list[Locality]] = {}
    for index, mention in enumerate(mentions):
        if mention.administrative_only:
            continue
        candidates = registry.search(mention.base_name)
        if not candidates:
            unresolved.append(Unresolved(
                mention=mention.text, reason="not_found", candidate_simcs=[]))
        elif any(candidate.is_city for candidate in candidates):
            pending[index] = candidates

    places: dict[str, Place] = {}
    if pending:
        payload = {
            "document": text,
            "mentions": [{
                "mention_index": index,
                "mention": mentions[index].model_dump(),
                "candidates": [candidate.model_dump() for candidate in candidates],
            } for index, candidates in pending.items()],
        }
        if len(json.dumps(payload, ensure_ascii=False)) > limits.candidate_characters:
            raise BoundError("Resolution payload exceeds its limit; candidates were not truncated.")
        if limits.model_calls < 2:
            raise BoundError("Model-call budget exhausted before resolution.")
        selections = model.generate(Selections, "resolve", payload).selections
        indexes = [selection.mention_index for selection in selections]
        if len(indexes) != len(set(indexes)) or set(indexes) != set(pending):
            raise ModelError("Resolver must return exactly one decision per pending mention.")
        for selection in selections:
            candidates = pending[selection.mention_index]
            mention = mentions[selection.mention_index]
            if selection.outcome == "ambiguous":
                if len(candidates) < 2:
                    raise ModelError("Resolver reported ambiguity without alternative candidates.")
                unresolved.append(Unresolved(
                    mention=mention.text, reason="ambiguous",
                    candidate_simcs=sorted(candidate.simc for candidate in candidates)))
                continue
            matches = [candidate for candidate in candidates if candidate.simc == selection.simc]
            if len(matches) != 1:
                raise ModelError("Resolver selected a SIMC outside this mention's candidates.")
            candidate = matches[0]
            if candidate.is_city:
                if candidate.simc not in places:
                    places[candidate.simc] = Place(**candidate.model_dump(), mentions=[mention.text])
                else:
                    places[candidate.simc].mentions.append(mention.text)

    final_places = [
        Place(**place.model_dump(exclude={"mentions"}),
              mentions=sorted(set(place.mentions)))
        for _, place in sorted(places.items())
    ]
    unique_unresolved = {
        (entry.mention, entry.reason, tuple(entry.candidate_simcs)): entry
        for entry in unresolved
    }
    result = Result(
        registry_as_of=registry.metadata["registry_as_of"],
        snapshot_id=registry.metadata["snapshot_id"], places=final_places,
        unresolved=[entry for _, entry in sorted(unique_unresolved.items())],
    )
    validate_result(result, text, registry)
    return result
