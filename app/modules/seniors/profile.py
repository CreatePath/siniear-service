from typing import Annotated, Literal
from uuid import UUID

from fastapi import Header
from pydantic import ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select

from app.core.errors import DomainError
from app.core.schemas import Input, Interests, Name, Region
from app.db.models.identity import MediaAsset

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Avatar = Literal["default", "leaf"]
VersionHeader = Annotated[str, Header(pattern=r'^"[1-9][0-9]*"$', max_length=12)]


class ProfileFields(Input):
    job_title: Name | None = None
    card_name_mode: Literal["nickname", "name"] = "nickname"
    age_band: Name | None = None
    avatar_key: Avatar = "default"
    photo_id: UUID | None = None
    experience: ShortText | None = None
    strengths: Interests = Field(default_factory=list)
    interests: Interests = Field(default_factory=list)
    can_share: Interests = Field(default_factory=list)
    want_to_learn: Interests = Field(default_factory=list)
    activity_goals: Interests = Field(default_factory=list)
    intro: ShortText | None = None


class ProfileCreate(ProfileFields):
    name: Name | None = None
    nickname: Name | None = None
    region_code: Region

    @model_validator(mode="after")
    def require_display_name(self):
        if self.nickname is None:
            if self.name is None:
                raise ValueError("이름 또는 닉네임이 필요합니다.")
            self.nickname = self.name
        return self


class ProfileEdits(ProfileFields):
    name: Name | None = None
    nickname: Name | None = None
    region_code: Region | None = None

    @model_validator(mode="after")
    def required_values(self):
        for key in ("name", "nickname", "region_code"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError("필수 항목은 지울 수 없습니다.")
        return self


class ProfilePatch(ProfileEdits):
    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set:
            raise ValueError("변경할 항목이 필요합니다.")
        return self


class Profile(ProfileCreate):
    model_config = ConfigDict(from_attributes=True)
    name: str | None
    nickname: Name
    id: UUID
    user_id: UUID
    version: int


def check_photo(session, user_id, photo_id):
    if photo_id and not session.scalar(
        select(MediaAsset.id).where(
            MediaAsset.id == photo_id,
            MediaAsset.owner_user_id == user_id,
            MediaAsset.purpose == "profile_photo",
        )
    ):
        raise DomainError(422, "VALIDATION_ERROR", "본인이 등록한 프로필 사진을 선택해 주세요.")


def check_name(mode, name):
    if mode == "name" and not name:
        raise DomainError(422, "VALIDATION_ERROR", "이름을 먼저 입력해 주세요.")


def profile_changes(senior, edits):
    values = edits.model_dump(exclude_unset=True)
    # Preserve the original display name for profiles created before names were editable.
    if senior.name is None and "name" not in values and "nickname" in values:
        if values["nickname"] != senior.nickname:
            values["name"] = senior.nickname
    check_name(values.get("card_name_mode", senior.card_name_mode), values.get("name", senior.name))
    return values


def edit_profile(session, senior, edits, version):
    if senior.version != version:
        raise DomainError(409, "PROFILE_CHANGED", "프로필이 변경되었습니다.")
    values = profile_changes(senior, edits)
    check_photo(session, senior.user_id, values.get("photo_id"))
    for field, value in values.items():
        setattr(senior, field, value)
    senior.version += 1
