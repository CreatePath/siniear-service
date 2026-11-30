from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import User
from app.db.models.identity import RefreshSession, Senior
from app.integrations import kakao
from tests.integration.test_groups_meetings import create_group, meeting_data

PROFILE = {
    "nickname": "가상 회원",
    "region_code": "TEST",
    "interests": ["산책"],
}


def bearer(token):
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def sign_in(api, monkeypatch):
    def verify(token):
        if token == "invalid":
            raise kakao.invalid_token()
        return {"sample-a": 101, "sample-b": 102}[token]

    monkeypatch.setattr(kakao, "verify_access_token", verify)
    monkeypatch.setattr(kakao, "unlink", lambda kakao_id: None)

    def login(token="sample-a"):
        response = api.post("/api/auth/kakao", json={"access_token": token})
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        return response.json()

    return login


def test_login_rotation_and_device_logout(api, db_engine, sign_in, monkeypatch):
    monkeypatch.setenv("DEV_AUTH_ENABLED", "false")
    get_settings.cache_clear()
    assert api.post("/api/auth/kakao", json={"access_token": "invalid"}).status_code == 401
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(RefreshSession)) == 0
        assert session.scalar(select(User.id).where(User.kakao_user_id.is_not(None))) is None
    with ThreadPoolExecutor(2) as pool:
        first, second = list(pool.map(sign_in, ["sample-a"] * 2))
    assert first["user_id"] == second["user_id"]
    actor = bearer(first["access_token"])
    assert api.get("/api/users/me", headers=actor).json()["senior_id"] is None
    assert api.get("/api/groups", headers=actor).json()["error"]["code"] == "PROFILE_REQUIRED"
    assert api.get("/api/groups").status_code == 401
    path = "/api/auth/refresh"
    body = {"refresh_token": first["refresh_token"]}
    assert api.get("/api/users/me", headers=bearer(first["refresh_token"])).status_code == 401
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: api.post(path, json=body), range(2)))
    assert sorted(r.status_code for r in results) == [200, 401]
    rotated = next(r.json() for r in results if r.status_code == 200)
    assert api.get("/api/users/me", headers=actor).status_code == 401
    actor = bearer(rotated["access_token"])
    assert (
        api.post(
            "/api/auth/logout", headers=actor, json={"refresh_token": second["refresh_token"]}
        ).status_code
        == 401
    )
    assert (
        api.post(
            "/api/auth/logout", headers=actor, json={"refresh_token": rotated["refresh_token"]}
        ).status_code
        == 204
    )
    assert api.get("/api/users/me", headers=actor).status_code == 401
    assert api.post(path, json={"refresh_token": rotated["refresh_token"]}).status_code == 401
    assert api.get("/api/users/me", headers=bearer(second["access_token"])).status_code == 200


def test_member_onboarding_and_ownership(api, sign_in):
    login = sign_in()
    actor = bearer(login["access_token"])
    assert api.get("/api/users/me", headers=bearer("dev:" + login["user_id"])).status_code == 401
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(lambda _: api.post("/api/seniors", headers=actor, json=PROFILE), range(2))
        )
    assert sorted(r.status_code for r in responses) == [201, 409]
    senior = next(r.json() for r in responses if r.status_code == 201)
    assert senior["version"] == 1
    assert "phone_number" not in senior and "call_agree" not in senior
    assert api.get("/api/users/me", headers=actor).json()["senior_id"] == senior["id"]
    path = "/api/seniors/" + senior["id"]
    assert api.get(path, headers=actor).json() == senior
    assert api.get(path).status_code == 403
    assert api.patch(path, headers={"If-Match": '"1"'}, json={"intro": "합성"}).status_code == 403
    assert api.patch(path, headers=actor, json={}).status_code == 422
    edit_headers = {**actor, "If-Match": '"1"'}
    assert api.patch(path, headers=edit_headers, json={"region_code": "B"}).json()["version"] == 2
    assert api.patch(path, headers=edit_headers, json={"nickname": "합성"}).status_code == 409
    assert api.get("/api/groups", headers=actor).status_code == 200


@pytest.mark.parametrize("nickname", [None, "합성 별명"])
def test_name_onboarding_and_independent_edits(api, db_engine, sign_in, nickname):
    actor = bearer(sign_in()["access_token"])
    body = {"name": "  합성 이름  ", "region_code": "TEST"}
    if nickname is not None:
        body["nickname"] = nickname
    created = api.post("/api/seniors", headers=actor, json=body)
    assert created.status_code == 201, created.text
    senior = created.json()
    assert senior["name"] == "합성 이름"
    assert senior["nickname"] == (nickname or "합성 이름")
    path = "/api/seniors/" + senior["id"]
    assert api.get(path, headers=actor).json() == senior

    for version, edits, expected in (
        (1, {"nickname": "새 별명"}, ("합성 이름", "새 별명")),
        (2, {"name": "새 이름"}, ("새 이름", "새 별명")),
        (3, {"nickname": "다음 별명"}, ("새 이름", "다음 별명")),
        (4, {"name": "최종 이름", "nickname": "최종 별명"}, ("최종 이름", "최종 별명")),
    ):
        headers = {**actor, "If-Match": f'"{version}"'}
        response = api.patch(path, headers=headers, json=edits)
        assert response.status_code == 200, response.text
        current = api.get(path, headers=actor).json()
        assert current == response.json()
        assert (current["name"], current["nickname"]) == expected
        assert current["version"] == version + 1
        assert api.patch(path, headers=headers, json=edits).status_code == 409

    with Session(db_engine) as session:
        stored = session.get(Senior, UUID(senior["id"]))
        assert (stored.name, stored.nickname) == ("최종 이름", "최종 별명")


def test_profile_create_requires_a_name_or_nickname(api, sign_in):
    actor = bearer(sign_in()["access_token"])
    for names in ({}, {"name": None}, {"name": " "}, {"nickname": " "}):
        result = api.post("/api/seniors", headers=actor, json={**names, "region_code": "TEST"})
        assert result.status_code == 422
    created = api.post(
        "/api/seniors",
        headers=actor,
        json={"name": "합성 이름", "card_name_mode": "name", "region_code": "TEST"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["name"] == created.json()["nickname"] == "합성 이름"


def test_expired_sessions_and_withdrawal_before_profile(api, db_engine, sign_in):
    old = sign_in()
    with Session(db_engine) as session, session.begin():
        row = session.scalar(select(RefreshSession))
        assert old["access_token"] != row.access_hash and old["refresh_token"] != row.refresh_hash
        row.access_expires_at = row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert api.get("/api/users/me", headers=bearer(old["access_token"])).status_code == 401
    assert (
        api.post("/api/auth/refresh", json={"refresh_token": old["refresh_token"]}).status_code
        == 401
    )
    current = sign_in()
    assert api.delete("/api/users/me", headers=bearer(current["access_token"])).status_code == 204
    assert api.get("/api/users/me", headers=bearer(current["access_token"])).status_code == 401
    assert sign_in()["user_id"] != old["user_id"]


def test_unlink_failure_rolls_back_and_retry_only_erases_owner(api, sign_in, monkeypatch):
    owner = sign_in()
    other = sign_in("sample-b")
    actor = bearer(owner["access_token"])
    other_actor = bearer(other["access_token"])
    api.headers.update(actor)
    assert api.post("/api/seniors", json=PROFILE).status_code == 201
    assert api.post("/api/seniors", json=PROFILE, headers=other_actor).status_code == 201
    group = create_group(api)
    join_path = f"/api/groups/{group['id']}/join-requests"
    request = api.post(join_path, headers={**other_actor, "Idempotency-Key": "apply"}).json()
    assert (
        api.patch(join_path + "/" + request["id"], json={"status": "approved"}).status_code == 200
    )
    payload = meeting_data()
    del payload["region_code"]
    meeting = api.post(f"/api/groups/{group['id']}/meetings", json=payload).json()
    path = f"/api/meetings/{meeting['id']}"
    assert (
        api.post(
            path + "/registrations", headers={**other_actor, "Idempotency-Key": "join"}
        ).status_code
        == 201
    )

    def fail(kakao_id):
        assert kakao_id == 101
        raise kakao.unavailable()

    monkeypatch.setattr(kakao, "unlink", fail)
    assert api.delete("/api/users/me").status_code == 503
    assert api.get(path).json()["participant_count"] == 1
    unlinked = []
    monkeypatch.setattr(kakao, "unlink", unlinked.append)
    assert api.delete("/api/users/me").status_code == 204
    assert unlinked == [101]
    assert api.get(path).status_code == 401
    assert api.get(path, headers=other_actor).status_code == 403
    other_id = api.get("/api/users/me", headers=other_actor).json()["senior_id"]
    assert (
        api.get(f"/api/seniors/{other_id}/registrations", headers=other_actor).json()["items"][0][
            "status"
        ]
        == "canceled"
    )
    assert api.get(f"/api/groups/{group['id']}", headers=other_actor).json()["status"] == "closed"
