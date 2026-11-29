import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models.interview import Interview, InterviewTurn
from app.db.models.registration import IdempotencyRecord
from app.integrations import interview_model
from app.modules.interviews.schemas import Draft
from tests.integration.conftest import auth


def start(api, key="begin"):
    response = api.post("/api/interviews", headers={"Idempotency-Key": key})
    assert response.status_code == 201, response.text
    return response.json()


def answer(api, row, key, **body):
    return api.post(
        f"/api/interviews/{row['id']}/answers",
        headers={"Idempotency-Key": key},
        json={"version": row["version"], "question_key": row["next_question"]["key"], **body},
    )


def ready(api, key="begin"):
    row = start(api, key)
    while row["next_question"]:
        res = answer(api, row, f"{key}-{row['version']}", answer="가상의 목공 활동")
        assert res.status_code == 200, res.text
        row = res.json()
    return row


def test_private_interview_follow_up_skip_and_retry(api, monkeypatch):
    row = start(api)
    assert start(api) == row
    path = "/api/interviews/" + row["id"]
    assert api.get(path, headers=auth("other")).status_code == 404
    assert (
        api.post(
            path + "/answers",
            headers={**auth("other"), "Idempotency-Key": "other"},
            json={"version": 1, "question_key": "experience", "answer": "합성"},
        ).status_code
        == 404
    )
    assert answer(api, row, "blank", answer="  ").status_code == 422
    assert answer(api, row, "both", answer="답", skip=True).status_code == 422
    with monkeypatch.context() as patch:

        def fail(*_, **kwargs):
            raise interview_model.unavailable()

        patch.setattr(interview_model, "next_question", fail)
        assert answer(api, row, "first", answer="목공").status_code == 503
    assert api.get(path).json() == row
    follow = answer(api, row, "first", answer="목공").json()
    assert follow["next_question"]["kind"] == "follow_up"
    assert follow == answer(api, row, "first", answer="목공").json()
    assert answer(api, row, "first", skip=True).status_code == 409
    assert answer(api, row, "stale", skip=True).status_code == 409
    following = answer(api, follow, "skip", skip=True).json()
    assert following["next_question"]["key"] == "strengths"
    assert following["draft"] is None


def test_withdraw_while_model_is_processing(api, monkeypatch, db_engine):
    row = start(api)

    def withdraw(*_, **kwargs):
        assert api.delete("/api/users/me").status_code == 204
        return None

    monkeypatch.setattr(interview_model, "next_question", withdraw)
    assert answer(api, row, "late", answer="가상의 활동").status_code == 404
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(InterviewTurn)) == 0


@pytest.mark.parametrize(
    "keys, expected", [(["a", "b"], [200, 409]), (["same", "same"], [200, 200])]
)
def test_two_answers_to_same_question(api, db_engine, monkeypatch, keys, expected):
    row = start(api)
    barrier = Barrier(2)

    def analyze(*_, **kwargs):
        barrier.wait(timeout=4)
        return {"key": "interests", "kind": "main", "text": "합성 질문"}

    monkeypatch.setattr(interview_model, "next_question", analyze)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda key: answer(api, row, key, answer="가상의 취미 활동"), keys))
    assert sorted(r.status_code for r in results) == expected
    if keys[0] == keys[1]:
        assert results[0].json() == results[1].json()
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(InterviewTurn)) == 1


def test_all_six_topics_allow_at_most_four_follow_ups(api, db_engine):
    row = start(api)
    topics = [
        "experience",
        "strengths",
        "interests",
        "can_share",
        "want_to_learn",
        "activity_goals",
    ]
    for topic in topics:
        assert row["next_question"]["key"] == topic
        for suffix in (".detail", ".detail2", ".detail3", ".detail4"):
            row = answer(api, row, str(row["version"]), answer="목공").json()
            assert row["next_question"]["kind"] == "follow_up"
            assert row["next_question"]["key"] == topic + suffix
        row = answer(api, row, str(row["version"]), answer="목공").json()
    assert row["status"] == "ready" and row["next_question"] is None
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(InterviewTurn)) == 30


def test_model_controls_start_and_skip_and_replay_does_not_regenerate(api, monkeypatch):
    histories = []

    def question(turns):
        histories.append(turns)
        return {
            "key": "interests" if not turns else "want_to_learn",
            "kind": "main",
            "text": "합성 대화 질문",
        }

    monkeypatch.setattr(interview_model, "next_question", question)
    row = start(api)
    assert row["next_question"]["key"] == "interests"
    assert start(api) == row
    assert len(histories) == 1
    following = answer(api, row, "skip", skip=True).json()
    assert following["next_question"]["key"] == "want_to_learn"
    assert histories[1] == [{"question": row["next_question"], "answer": None}]
    assert answer(api, row, "skip", skip=True).json() == following
    assert len(histories) == 2


def test_start_model_failure_has_no_partial_session_and_can_retry(api, monkeypatch, db_engine):
    with monkeypatch.context() as patch:

        def fail(*args, **kwargs):
            raise interview_model.unavailable()

        patch.setattr(interview_model, "next_question", fail)
        assert api.post("/api/interviews", headers={"Idempotency-Key": "begin"}).status_code == 503
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(Interview)) == 0
        assert session.scalar(select(func.count()).select_from(IdempotencyRecord)) == 0
    assert start(api)["status"] == "active"


def test_same_key_concurrent_starts_create_one_session(api, monkeypatch, db_engine):
    barrier = Barrier(2)
    original = interview_model.next_question

    def question(turns):
        barrier.wait(timeout=4)
        return original(turns)

    monkeypatch.setattr(interview_model, "next_question", question)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: start(api), range(2)))
    assert results[0] == results[1]
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(Interview)) == 1


def test_withdraw_while_first_question_is_processing(api, monkeypatch, db_engine):
    original = interview_model.next_question

    def question(turns):
        assert api.delete("/api/users/me").status_code == 204
        return original(turns)

    monkeypatch.setattr(interview_model, "next_question", question)
    assert api.post("/api/interviews", headers={"Idempotency-Key": "begin"}).status_code == 404
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(Interview)) == 0


def test_summary_failure_does_not_consume_last_answer(api, monkeypatch, db_engine):
    row = start(api)
    while row["next_question"]["key"] != "activity_goals":
        row = answer(api, row, str(row["version"]), skip=True).json()
    with monkeypatch.context() as patch:

        def fail(*args, **kwargs):
            raise interview_model.unavailable()

        patch.setattr(interview_model, "summarize", fail)
        assert answer(api, row, "last", answer="가상의 활동").status_code == 503
    assert api.get("/api/interviews/" + row["id"]).json() == row
    result = answer(api, row, "last", answer="가상의 활동").json()
    assert result["status"] == "ready"
    assert result["draft"]["experience"] is None
    assert result["draft"]["strengths"] == []
    assert result["draft"]["activity_goals"] == ["가상의 활동"]
    assert answer(api, row, "last", answer="가상의 활동").json() == result
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(InterviewTurn)) == 6


def test_gemini_conversation_and_repaired_draft_through_api(api, monkeypatch, db_engine):
    monkeypatch.setenv("INTERVIEW_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_INTERVIEW_MODEL", "test-model")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    get_settings.cache_clear()
    draft = {**Draft().model_dump(), "experience": "합성 재배 경험", "want_to_learn": ["합성 악기"]}
    outputs = iter(
        [
            {
                "topic": "want_to_learn",
                "text": "새로 배우고 싶은 것이 있으세요?",
                "covered_topics": [],
            },
            {
                "topic": "experience",
                "text": "악기를 배우고 싶으시군요. 전에는 어떤 일을 하셨나요?",
                "covered_topics": ["want_to_learn"],
            },
            {"topic": None, "text": None, "covered_topics": list(interview_model.TOPICS)},
            {"experience": "합성 재배 경험"},
            draft,
        ]
    )
    requests = []

    def respond(request, timeout):
        requests.append(json.loads(request.data))
        return BytesIO(
            json.dumps(
                {
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": json.dumps(next(outputs))}]},
                        }
                    ]
                }
            ).encode()
        )

    monkeypatch.setattr(interview_model, "urlopen", respond)
    row = start(api)
    assert row["next_question"]["key"] == "want_to_learn"
    assert start(api) == row
    row = answer(api, row, "learn", answer="합성 악기를 배우고 싶어요.").json()
    assert row["next_question"]["key"] == "experience"
    response = answer(
        api,
        row,
        "finish",
        answer="합성 재배를 했어요. 다른 관심이나 강점, 나누거나 함께할 활동은 아직 모르겠어요.",
    )
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "ready" and result["next_question"] is None
    assert result["draft"] == draft
    assert api.get("/api/interviews/" + row["id"]).json() == result
    assert api.get("/api/interviews/" + row["id"], headers=auth("other")).status_code == 404
    assert len(requests) == 5
    with Session(db_engine) as session:
        stored = session.get(Interview, row["id"])
        assert stored.draft == draft
        assert session.scalar(select(func.count()).select_from(InterviewTurn)) == 2


def test_legacy_active_question_and_partial_draft_still_load(api, db_engine):
    row = start(api)
    with Session(db_engine) as session, session.begin():
        stored = session.get(Interview, row["id"])
        stored.next_question = {
            "key": "experience",
            "kind": "main",
            "text": "은퇴 전에는 어떤 일을 하셨나요?",
        }
    row = api.get("/api/interviews/" + row["id"]).json()
    following = answer(api, row, "legacy", answer="가상의 재배 경험").json()
    assert following["next_question"]["key"] == "strengths"
    with Session(db_engine) as session, session.begin():
        stored = session.get(Interview, row["id"])
        stored.status, stored.next_question, stored.draft = (
            "ready",
            None,
            {
                "intro": "가" * 60,
                "activity_style": "social",
                "disposition": "합성 성향",
            },
        )
    assert api.get("/api/interviews/" + row["id"]).json()["draft"] == {"intro": "가" * 60}
