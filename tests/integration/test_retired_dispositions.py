import json

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.db.models.interview import Card, Interview
from scripts.seed_dev import ids, seed
from tests.integration.conftest import auth
from tests.integration.test_exchange_book import offer, personal
from tests.integration.test_interviews import ready
from tests.integration.test_personal_cards import confirmation


@pytest.mark.parametrize(
    "field,value", [("activity_style", "social"), ("disposition", "합성 성향")]
)
def test_retired_fields_cannot_be_created_confirmed_or_published(api, field, value):
    create = {"nickname": "합성 회원", "region_code": "11110", field: value}
    assert api.post("/api/seniors", headers=auth("unverified"), json=create).status_code == 422
    row = ready(api)
    assert field not in row["draft"]
    body = confirmation(row)
    path = f"/api/interviews/{row['id']}"
    for suffix in ("preview", "confirm"):
        for payload in (
            {**body, "profile": {field: value}},
            {**body, "visible_fields": [field]},
        ):
            assert (
                api.post(
                    path + "/" + suffix, headers={"Idempotency-Key": "removed"}, json=payload
                ).status_code
                == 422
            )
    assert api.get(path).json()["status"] == "ready"
    assert api.get("/api/me/cards").json()["items"] == []


def test_old_draft_and_card_do_not_expose_retired_values(api, db_engine):
    card = personal(api, "owner")
    with Session(db_engine) as session, session.begin():
        session.get(Card, card["id"]).visible_fields = ["disposition", "experience"]
    current = api.get("/api/cards/" + card["id"]).json()
    assert current["visible_fields"] == ["experience"]
    assert "disposition" not in current["fields"]
    token = offer(api, "owner", card)
    preview = api.post(
        "/api/exchange-offers/preview", headers=auth("member"), json={"token": token}
    )
    assert preview.status_code == 200
    assert "disposition" not in preview.json()["card"]["fields"]

    row = ready(api)
    with Session(db_engine) as session, session.begin():
        session.get(Interview, row["id"]).draft = {
            "intro": "합성 소개",
            "activity_style": "social",
            "disposition": "합성 성향",
        }
    path = f"/api/interviews/{row['id']}"
    assert api.get(path).json()["draft"] == {"intro": "합성 소개"}
    body = {**confirmation(row), "card_version": card["version"]}
    response = api.post(path + "/confirm", headers={"Idempotency-Key": "old-draft"}, json=body)
    assert response.status_code == 200
    assert {"activity_style", "disposition"}.isdisjoint(response.json()["profile"])
    assert (
        api.post(path + "/confirm", headers={"Idempotency-Key": "old-draft"}, json=body).json()
        == response.json()
    )


def test_migration_removes_only_retired_profile_data(schema_engine):
    with schema_engine.begin() as connection:
        config = Config("alembic.ini")
        config.attributes["connection"] = connection
        command.upgrade(config, "aa2611000009")
        with Session(connection) as session, session.begin():
            seed(session)
            session.add(
                Interview(
                    senior_id=ids("owner")[1],
                    status="ready",
                    profile_version=1,
                    draft={
                        "activity_style": "social",
                        "disposition": "합성 성향",
                        "intro": "합성 소개",
                    },
                )
            )
            session.add(
                Card(
                    senior_id=ids("owner")[1],
                    template_key="default",
                    visible_fields=["intro", "disposition", "experience"],
                )
            )
        connection.execute(
            text("UPDATE seniors SET activity_style='social', disposition='합성 성향'")
        )
        before = connection.execute(
            text("SELECT id, nickname, experience, version FROM seniors ORDER BY id")
        ).all()
        command.upgrade(config, "head")
        columns = {column["name"] for column in inspect(connection).get_columns("seniors")}
        assert {"activity_style", "disposition"}.isdisjoint(columns)
        assert connection.scalar(text("SELECT draft FROM interviews")) == {"intro": "합성 소개"}
        assert connection.scalar(text("SELECT visible_fields FROM cards")) == [
            "intro",
            "experience",
        ]
        assert (
            connection.execute(
                text("SELECT id, nickname, experience, version FROM seniors ORDER BY id")
            ).all()
            == before
        )
        command.downgrade(config, "aa2611000009")
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM seniors "
                    "WHERE activity_style IS NOT NULL OR disposition IS NOT NULL"
                )
            )
            == 0
        )
        command.upgrade(config, "head")


def test_openapi_excludes_retired_profile_fields(client):
    schemas = client.get("/api/openapi.json").json()["components"]["schemas"]
    for name in ("Profile", "ProfileCreate", "ProfileEdits", "ProfilePatch", "Draft"):
        assert {"activity_style", "disposition"}.isdisjoint(schemas[name]["properties"])
    for name in ("CardSettings", "CardPatch", "Confirmation", "CardView", "GroupCardView"):
        assert '"disposition"' not in json.dumps(schemas[name])
