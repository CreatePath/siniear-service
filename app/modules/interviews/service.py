from sqlalchemy import select

from app.core.errors import DomainError
from app.core.idempotency import remember, replay
from app.db.models.identity import Senior, User
from app.db.models.interview import Interview, InterviewTurn
from app.integrations import interview_model
from app.modules.interviews.schemas import InterviewView


def owned(session, senior_id, interview_id, *, lock=False):
    query = select(Interview).where(Interview.id == interview_id, Interview.senior_id == senior_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = session.scalar(query)
    if row is None:
        raise DomainError(404, "INTERVIEW_NOT_FOUND", "인터뷰를 찾을 수 없습니다.")
    return row


def changed():
    return DomainError(409, "INTERVIEW_CHANGED", "최신 인터뷰 상태를 확인해 주세요.")


def start(session, actor, key):
    args = ("C", str(actor.senior_id), "interview.start", key, {})
    with session.begin():
        record = replay(session, *args)
        if record:
            return InterviewView.model_validate(owned(session, actor.senior_id, record.resource_id))

    # External I/O must not hold an advisory/row lock or resurrect a withdrawn profile.
    question = interview_model.next_question([])
    with session.begin():
        record = replay(session, *args)
        if record:
            return InterviewView.model_validate(owned(session, actor.senior_id, record.resource_id))
        user = session.scalar(
            select(User)
            .where(User.id == actor.user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if user is None or user.withdrawn_at is not None:
            raise DomainError(404, "PROFILE_NOT_FOUND", "프로필을 찾을 수 없습니다.")
        senior = session.scalar(
            select(Senior)
            .where(Senior.id == actor.senior_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if senior is None:
            raise DomainError(404, "PROFILE_NOT_FOUND", "프로필을 찾을 수 없습니다.")
        row = Interview(
            senior_id=actor.senior_id,
            next_question=question,
            profile_version=senior.version,
        )
        session.add(row)
        session.flush()
        remember(session, *args, 201, {}, resource_id=row.id)
        return InterviewView.model_validate(row)


def validate_answer(row, data):
    if (
        row.status != "active"
        or row.version != data.version
        or row.next_question["key"] != data.question_key
    ):
        raise changed()


def answer(session, actor, interview_id, data, key):
    payload = {"interview_id": interview_id, **data.model_dump()}
    args = ("C", str(actor.senior_id), "interview.answer", key, payload)
    with session.begin():
        replayed = replay(session, *args)
        row = owned(session, actor.senior_id, interview_id, lock=True)
        if replayed:
            return InterviewView.model_validate(row)
        validate_answer(row, data)
        turns = [
            {"question": t.question, "answer": t.answer}
            for t in session.scalars(
                select(InterviewTurn)
                .where(InterviewTurn.interview_id == row.id)
                .order_by(InterviewTurn.seq)
            )
        ]
        current = row.next_question
        turns.append({"question": current, "answer": data.answer})

    following = interview_model.next_question(turns)
    draft = interview_model.summarize(turns) if following is None else None

    with session.begin():
        replayed = replay(session, *args)
        row = owned(session, actor.senior_id, interview_id, lock=True)
        if replayed:
            return InterviewView.model_validate(row)
        validate_answer(row, data)
        session.add(
            InterviewTurn(
                interview_id=row.id,
                seq=row.version,
                question=current,
                answer=data.answer,
                skipped=data.skip,
            )
        )
        row.next_question = following
        row.version += 1
        if following is None:
            row.status, row.draft = "ready", draft
        remember(session, *args, 200, {}, resource_id=row.id)
        return InterviewView.model_validate(row)
