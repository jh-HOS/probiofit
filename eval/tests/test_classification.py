import json

import httpx2 as httpx
import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.runnables import RunnableLambda
from probiofit_eval import classification
from probiofit_eval.classification import (
    EvidenceLink,
    EvidenceProposal,
    Quality,
    classify_dev_batch,
    make_anthropic_classifier,
    record_two_reviews,
)

LINK = EvidenceLink("Example strain", "example-domain")
FIELDS = {
    "publication": {
        "design": "rct",
        "n_randomized": 30,
        "population_age_min": 18,
        "population_age_max": 65,
        "population_sex": "both",
        "pregnancy": "unmentioned",
        "sponsor_type": "unknown",
    },
    "links": {
        "link-1": {
            "strain_specificity": "strain",
            "outcome_level": "primary",
            "direction": "unknown",
        }
    },
}


def unexpected(*args, **kwargs):
    pytest.fail("Unexpected abstract or provider access")


@pytest.mark.parametrize("assignments", [{"1": "dev", "2": "test"}, {"1": "dev"}])
def test_mixed_batch_rejected_before_access(assignments) -> None:
    with pytest.raises(ValueError, match="development split"):
        classify_dev_batch(assignments, {"1": {}, "2": {}}, unexpected, RunnableLambda(unexpected))


def test_approval_is_required() -> None:
    with pytest.raises(ValueError, match="OQ-16"):
        make_anthropic_classifier(approved_model="example", api_key="example")


def test_langchain_structured_batch_and_cache_boundary(monkeypatch) -> None:
    requests = []

    def send(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/messages"
        body = json.loads(request.content)
        requests.append(body)
        # The second response has a schema violation that the actual parser must catch.
        content = (
            FIELDS
            if len(requests) == 1
            else {**FIELDS, "publication": {**FIELDS["publication"], "n_randomized": "30"}}
        )
        return httpx.Response(
            200,
            json={
                "id": "msg_example",
                "type": "message",
                "role": "assistant",
                "model": "example",
                "stop_reason": "tool_use",
                "stop_sequence": None,
                "usage": {"input_tokens": 100, "output_tokens": 100},
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_example",
                        "name": body["tools"][0]["name"],
                        "input": content,
                    }
                ],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        monkeypatch.setattr(
            classification,
            "ChatAnthropic",
            lambda **kwargs: ChatAnthropic(**kwargs, http_client=client),
        )
        model = make_anthropic_classifier(
            approved_model="example", api_key="example", oq16_approved=True
        )

        def invoke(messages):
            try:
                return model.invoke(messages)
            except Exception as error:
                pytest.fail(str(error))

        result = classify_dev_batch(
            {"1": "dev", "2": "dev"},
            {"1": {"link-1": LINK}, "2": {"link-1": LINK}},
            lambda pmid: f"Example abstract {pmid}",
            RunnableLambda(invoke),
            quality=Quality(responses=18),
        )

    assert len(requests) == 2
    first, second = requests
    assert first["system"] == second["system"]
    assert first["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "Example abstract" not in str(first["system"])
    assert "Example abstract 1" in str(first["messages"])
    assert result.suggestions == {"1": EvidenceProposal.model_validate(FIELDS)}
    assert result.manual == {"2": "schema_violation"}
    assert result.quality.metrics()["schema_violation_rate"] == 0.05
    assert not result.quality.stopped


def test_schema_stop_suppresses_suggestions_and_routes_to_manual() -> None:
    proposal = EvidenceProposal.model_validate(FIELDS)
    result = classify_dev_batch(
        {"1": "dev", "2": "dev"},
        {"1": {"link-1": LINK}, "2": {"wrong-link": LINK}},
        lambda _: "Example abstract",
        RunnableLambda(lambda _: {"parsed": proposal}),
    )
    assert result.quality.metrics()["schema_violation_rate"] == 0.5
    assert result.quality.stopped
    assert result.suggestions == {}
    assert result.manual == {"1": "quality_stop", "2": "schema_violation"}
    next_batch = classify_dev_batch(
        {"3": "dev"},
        {"3": {}},
        unexpected,
        RunnableLambda(unexpected),
        quality=result.quality,
    )
    assert next_batch.manual == {"3": "quality_stop"}


def test_two_reviewer_disagreement_is_field_based() -> None:
    first = EvidenceProposal.model_validate(FIELDS)
    second = EvidenceProposal.model_validate(
        {**FIELDS, "publication": {**FIELDS["publication"], "population_age_max": 64}}
    )
    quality = Quality()
    for _ in range(4):
        quality = record_two_reviews(quality, first, first)
    quality = record_two_reviews(quality, first, second)
    assert quality.metrics()["field_disagreement_rates"]["publication.population_age"] == 0.2
    assert not quality.stopped
    quality = record_two_reviews(quality, first, second)
    assert quality.disagreements["publication.population_age"] == 2
    assert quality.reviewed["publication.population_age"] == 6
    assert quality.reviewed["link.direction"] == 6
    assert quality.stopped
