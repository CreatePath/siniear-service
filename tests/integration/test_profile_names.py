from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.orm import Session

from app.db.models.identity import Senior
from scripts.seed_dev import ids
from tests.integration.conftest import auth
from tests.integration.test_interviews import ready
from tests.integration.test_personal_cards import confirmation


def test_legacy_name_is_preserved_on_first_nickname_change(api, db_engine):
    path = f"/api/seniors/{ids('owner')[1]}"
    before = api.get(path).json()
    assert before["name"] is None
    for version, nickname in ((1, "첫 별명"), (2, "다음 별명")):
        result = api.patch(path, headers={"If-Match": f'"{version}"'}, json={"nickname": nickname})
        assert result.status_code == 200, result.text
        assert result.json()["name"] == before["nickname"]
        assert result.json()["nickname"] == nickname
    with Session(db_engine) as session:
        stored = session.get(Senior, ids("owner")[1])
        assert stored.name == before["nickname"] and stored.nickname == "다음 별명"


def test_profile_name_edits_require_owner_valid_value_and_current_version(api):
    path = f"/api/seniors/{ids('owner')[1]}"
    before = api.get(path).json()
    version = {"If-Match": '"1"'}
    assert (
        api.patch(
            path, headers={**auth("other"), **version}, json={"name": "타인 이름"}
        ).status_code
        == 403
    )
    for field in ("name", "nickname"):
        for value in (None, "", "  ", "x" * 101):
            assert api.patch(path, headers=version, json={field: value}).status_code == 422
    assert api.get(path).json() == before
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(
                lambda body: api.patch(path, headers=version, json=body),
                [{"name": "수정 이름"}, {"nickname": "수정 별명"}],
            )
        )
    assert sorted(response.status_code for response in responses) == [200, 409]
    saved = next(response.json() for response in responses if response.status_code == 200)
    assert api.get(path).json() == saved and saved["version"] == 2
    if saved["nickname"] == "수정 별명":
        assert saved["name"] == before["nickname"]
    else:
        assert saved["name"] == "수정 이름" and saved["nickname"] == before["nickname"]


def test_name_and_display_mode_can_be_updated_together(api):
    path = f"/api/seniors/{ids('owner')[1]}"
    before = api.get(path).json()
    updated = api.patch(
        path,
        headers={"If-Match": '"1"'},
        json={"name": "새 이름", "card_name_mode": "name"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "새 이름"
    assert updated.json()["nickname"] == before["nickname"]
    assert updated.json()["card_name_mode"] == "name"
    assert api.get(path).json() == updated.json()


@pytest.mark.parametrize("explicit_name", [False, True])
def test_name_preview_and_confirmation_agree_without_mutating_preview(api, explicit_name):
    path = f"/api/seniors/{ids('owner')[1]}"
    before = api.get(path).json()
    row = ready(api)
    edits = {"nickname": "확정 별명", "card_name_mode": "name"}
    if explicit_name:
        edits["name"] = "확정 이름"
    expected_name = edits.get("name", before["nickname"])
    body = {**confirmation(row), "profile": edits}
    interview = f"/api/interviews/{row['id']}"
    preview = api.post(interview + "/preview", json=body)
    assert preview.status_code == 200, preview.text
    assert preview.json()["name"] == expected_name
    assert api.get(path).json() == before
    headers = {"Idempotency-Key": "confirm-name"}
    result = api.post(interview + "/confirm", headers=headers, json=body)
    assert result.status_code == 200, result.text
    confirmed = result.json()
    assert confirmed["profile"]["name"] == expected_name
    assert confirmed["profile"]["nickname"] == "확정 별명"
    assert confirmed["card"]["name"] == expected_name
    assert {key: confirmed["card"][key] for key in preview.json()} == preview.json()
    assert api.post(interview + "/confirm", headers=headers, json=body).json() == confirmed
    assert api.get(path).json() == confirmed["profile"]
    card_path = "/api/cards/" + confirmed["card"]["id"]
    changed = api.patch(path, headers={"If-Match": '"2"'}, json={"name": "이후 이름"})
    assert changed.status_code == 200
    assert changed.json()["nickname"] == "확정 별명"
    assert api.get(card_path).json()["name"] == "이후 이름"
    switched = api.patch(path, headers={"If-Match": '"3"'}, json={"card_name_mode": "nickname"})
    assert switched.status_code == 200
    assert api.get(card_path).json()["name"] == "확정 별명"
