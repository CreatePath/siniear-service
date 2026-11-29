import json
from io import BytesIO

import pytest
from pydantic import ValidationError

from app.core.config import get_settings
from app.core.errors import DomainError
from app.integrations import interview_model
from app.modules.interviews.schemas import Draft


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setenv("INTERVIEW_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_INTERVIEW_MODEL", "test-model")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    get_settings.cache_clear()

    def install(*outputs):
        replies = iter(outputs)
        requests = []

        def respond(request, timeout):
            assert request.full_url.endswith("/models/test-model:generateContent")
            assert timeout == 20
            requests.append(json.loads(request.data))
            output = next(replies)
            if isinstance(output, Exception):
                raise output
            result = {
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {"text": output if isinstance(output, str) else json.dumps(output)}
                            ]
                        },
                    }
                ]
            }
            return BytesIO(json.dumps(result).encode())

        monkeypatch.setattr(interview_model, "urlopen", respond)
        return requests

    try:
        yield install
    finally:
        get_settings.cache_clear()


def turn(topic="experience", answer="합성 답변", text="합성 질문"):
    return {"question": {"key": topic, "text": text, "kind": "main"}, "answer": answer}


def step(topic="interests", text="요즘 즐기는 활동은 무엇인가요?", covered=()):
    return {"topic": topic, "text": text, "covered_topics": list(covered)}


def test_model_writes_first_question_and_can_choose_topic_order(gemini):
    requests = gemini(
        step("want_to_learn", "함께 프로필을 만들어 볼까요? 배우고 싶은 것이 있으세요?")
    )
    question = interview_model.next_question([])
    assert question["key"] == "want_to_learn" and question["kind"] == "main"
    assert question["text"].startswith("함께 프로필")
    assert json.loads(requests[0]["contents"][0]["parts"][0]["text"]) == []


def test_full_history_drives_follow_up_transition_and_early_finish(gemini):
    turns = [turn(answer="가상의 재배 경험과 배우고 싶은 활동")]
    requests = gemini(step("experience", "어떤 식물을 돌보셨나요?"))
    assert interview_model.next_question(turns)["key"] == "experience.detail"
    assert json.loads(requests[0]["contents"][0]["parts"][0]["text"]) == turns
    gemini(step(covered=("experience", "want_to_learn")))
    assert interview_model.next_question(turns)["key"] == "interests"
    gemini(step(None, None, interview_model.TOPICS))
    assert interview_model.next_question(turns) is None


@pytest.mark.parametrize(
    "invalid",
    [
        step(None, None),
        step("experience", "합성 질문"),
        step("experience", " 합성   질문! "),
        step("experience", "새 질문", ("experience",)),
        {**step(), "owner_id": "not-an-authority"},
        step("invalid", "잘못된 주제"),
        step(None, "종료하지 않는 문장"),
        "not json",
    ],
)
def test_invalid_decision_is_repaired_once(gemini, invalid):
    requests = gemini(invalid, step())
    question = interview_model.next_question([turn()])
    assert question["key"] == "interests"
    assert len(requests) == 2
    assert len(requests[1]["systemInstruction"]["parts"]) == 2


def test_cannot_finish_without_a_first_question(gemini):
    gemini(step(None, None, interview_model.TOPICS), step())
    assert interview_model.next_question([])["key"] == "interests"


@pytest.mark.parametrize(
    "turns",
    [
        [turn(answer=None)],
        [
            turn("experience" + suffix)
            for suffix in ("", ".detail", ".detail2", ".detail3", ".detail4")
        ],
    ],
)
def test_skipped_or_exhausted_topic_cannot_be_reopened(gemini, turns):
    requests = gemini(step("experience", "다시 질문"), step())
    assert interview_model.next_question(turns)["key"] == "interests"
    assert len(requests) == 2


def test_all_skipped_finishes_without_fabrication_or_model_call(gemini):
    requests = gemini()
    turns = [turn(topic, answer=None) for topic in interview_model.TOPICS]
    assert interview_model.next_question(turns) is None
    assert interview_model.summarize(turns) == Draft().model_dump()
    assert requests == []


def test_gemini_allows_five_unique_questions_per_topic_then_finishes(gemini):
    topics = (
        "experience",
        "strengths",
        "interests",
        "can_share",
        "want_to_learn",
        "activity_goals",
    )
    outputs = [
        step(topic, f"합성 {topic} 질문 {number}") for topic in topics for number in range(1, 6)
    ]
    requests = gemini(*outputs)
    turns = []
    for topic in topics:
        for suffix in ("", ".detail", ".detail2", ".detail3", ".detail4"):
            question = interview_model.next_question(turns)
            assert question["key"] == topic + suffix
            assert question["kind"] == ("main" if not suffix else "follow_up")
            turns.append({"question": question, "answer": "합성 답변"})
    assert interview_model.next_question(turns) is None
    assert len(requests) == 30


def test_playground_accepts_thirty_turns_and_rejects_thirty_one():
    from scripts.interview_playground import Conversation

    turns = [
        turn(topic + suffix)
        for topic in interview_model.TOPICS
        for suffix in ("", ".detail", ".detail2", ".detail3", ".detail4")
    ]
    assert len(Conversation(turns=turns).turns) == 30
    with pytest.raises(ValidationError):
        Conversation(turns=[*turns, turn()])


def test_summary_repairs_missing_fields_and_retains_explicit_unknowns(gemini):
    full = {**Draft().model_dump(), "experience": "합성 재배 경험", "want_to_learn": ["합성 활동"]}
    partial = dict(full)
    del partial["want_to_learn"]
    requests = gemini(partial, full)
    turns = [turn(), turn("strengths", answer=None)]
    assert interview_model.summarize(turns) == full
    assert len(requests) == 2
    schema = requests[0]["generationConfig"]["responseJsonSchema"]
    assert set(schema["required"]) == set(Draft.model_fields)
    assert json.loads(requests[1]["contents"][0]["parts"][0]["text"]) == turns
    assert "want_to_learn" in requests[1]["systemInstruction"]["parts"][1]["text"]


@pytest.mark.parametrize(
    "invalid",
    [
        {"intro": "합성 소개"},
        {**Draft().model_dump(), "intro": "가" * 49},
        {**Draft().model_dump(), "activity_style": "invalid"},
        {**Draft().model_dump(), "activity_style": "social"},
        {**Draft().model_dump(), "disposition": "합성 성향"},
        {**Draft().model_dump(), "senior_id": "not-an-authority"},
        "not json",
    ],
)
def test_persistently_invalid_summary_is_not_accepted(gemini, invalid):
    requests = gemini(invalid, invalid)
    with pytest.raises(DomainError) as error:
        interview_model.summarize([turn()])
    assert error.value.status == 503
    assert len(requests) == 2


def test_timeout_is_not_retried_as_output_repair(gemini):
    requests = gemini(TimeoutError())
    with pytest.raises(DomainError) as error:
        interview_model.next_question([])
    assert error.value.status == 503
    assert len(requests) == 1


@pytest.mark.parametrize(
    "fields",
    [
        {"experience": "가" * 25},
        {"want_to_learn": ["가" * 25]},
        {"interests": ["가", "나", "다", "라"]},
        {"intro": "가" * 49},
        {"intro": "위 문장\n아래 문장"},
    ],
)
def test_new_draft_limits_do_not_break_stored_drafts(fields):
    Draft.model_validate(fields)
    with pytest.raises(ValidationError):
        interview_model.GeneratedDraft.model_validate(fields)


def test_long_demo_answers_fit_and_have_an_excerpt_marker(monkeypatch):
    monkeypatch.setenv("INTERVIEW_PROVIDER", "fake")
    get_settings.cache_clear()
    try:
        turn = {"question": {"key": "want_to_learn"}, "answer": "긴 합성 답변 " * 12}
        result = interview_model.summarize([turn, turn])
        assert len(result["want_to_learn"]) == 1
        assert result["want_to_learn"][0].endswith("…") and len(result["want_to_learn"][0]) <= 24
        assert result["intro"].endswith("…") and len(result["intro"]) <= 48
    finally:
        get_settings.cache_clear()
