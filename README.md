# 신이어 백엔드 서버

## API 요약

각 기능별로 구현된 API들 요약.

자세한 정보는 실행 후 Swagger UI (/api/docs) 참고

### 인증·계정


| 메서드    | 경로                  | 설명                        |
| ------ | ------------------- | ------------------------- |
| POST   | `/api/auth/kakao`   | 카카오 토큰으로 로그인하고 앱 인증 토큰 발급 |
| POST   | `/api/auth/refresh` | 인증 토큰 갱신                  |
| POST   | `/api/auth/logout`  | 현재 로그인 세션 로그아웃            |
| GET    | `/api/users/me`     | 내 계정과 프로필 연결 정보 조회        |
| DELETE | `/api/users/me`     | 회원 탈퇴 및 개인 자료 정리          |


### 프로필·사진


| 메서드   | 경로                                  | 설명                |
| ----- | ----------------------------------- | ----------------- |
| POST  | `/api/seniors`                      | 내 프로필 등록          |
| GET   | `/api/seniors/{senior_id}`          | 내 프로필 조회          |
| PATCH | `/api/seniors/{senior_id}`          | 내 프로필 수정          |
| POST  | `/api/me/profile-photos`            | 프로필 사진 업로드        |
| GET   | `/api/me/profile-photos/{photo_id}` | 내가 업로드한 프로필 사진 조회 |


### AI 인터뷰


| 메서드  | 경로                                       | 설명                       |
| ---- | ---------------------------------------- | ------------------------ |
| POST | `/api/interviews`                        | 인터뷰 시작 및 첫 질문 생성         |
| GET  | `/api/interviews/{interview_id}`         | 내 인터뷰 상태·질문·비공개 초안 조회    |
| POST | `/api/interviews/{interview_id}/answers` | 답변 또는 건너뛰기 제출 및 다음 질문 진행 |
| POST | `/api/interviews/{interview_id}/preview` | 수정한 프로필로 명함 미리보기         |
| POST | `/api/interviews/{interview_id}/confirm` | 본인이 확인한 프로필·개인 명함 확정     |


### 개인·소속 명함


| 메서드    | 경로                           | 설명                               |
| ------ | ---------------------------- | -------------------------------- |
| GET    | `/api/me/cards`              | 내 개인·소속 명함 목록 조회                 |
| POST   | `/api/me/cards`              | 개인 명함 직접 생성                      |
| GET    | `/api/cards/{card_id}`       | 내 명함 또는 교환한 상대의 공개 명함 조회         |
| PATCH  | `/api/cards/{card_id}`       | 명함 디자인·공개 항목 및 소속 명함 역할·대표 칭호 수정 |
| DELETE | `/api/cards/{card_id}`       | 내 개인 명함 삭제                       |
| GET    | `/api/cards/{card_id}/photo` | 열람 권한과 공개 설정에 따른 명함 사진 조회        |


### 명함 교환·받은 명함첩


| 메서드  | 경로                                      | 설명                        |
| ---- | --------------------------------------- | ------------------------- |
| POST | `/api/exchange-offers`                  | 내 명함의 일회성 교환 제안 생성        |
| POST | `/api/exchange-offers/preview`          | 교환 제안 토큰으로 상대 명함 미리보기     |
| GET  | `/api/exchange-offers/{offer_id}/photo` | 유효한 교환 제안의 공개 사진 조회       |
| POST | `/api/exchanges`                        | 내 명함으로 교환 수락 및 양측 명함첩에 반영 |
| GET  | `/api/me/exchanges`                     | 내 명함 교환 이력 조회             |
| GET  | `/api/me/card-book`                     | 받은 명함 목록·검색·즐겨찾기 필터 조회    |
| GET  | `/api/me/card-book/{card_id}`           | 받은 명함 상세 조회               |
| PUT  | `/api/me/card-book/{card_id}/favorite`  | 받은 명함 즐겨찾기 설정·해제          |


### 동호회·가입


| 메서드    | 경로                                                  | 설명                    |
| ------ | --------------------------------------------------- | --------------------- |
| GET    | `/api/groups`                                       | 동호회 목록 조회·검색          |
| POST   | `/api/groups`                                       | 동호회 개설                |
| GET    | `/api/groups/{group_id}`                            | 동호회 상세 조회             |
| PATCH  | `/api/groups/{group_id}`                            | 동호회 정보 수정·운영 종료       |
| GET    | `/api/me/group-recommendations`                     | 내 프로필 기반 동호회 추천       |
| POST   | `/api/group-badges`                                 | 동호회 대표 이미지 업로드        |
| GET    | `/api/groups/{group_id}/badge`                      | 동호회 대표 이미지 조회         |
| POST   | `/api/groups/{group_id}/join-requests`              | 동호회 가입 신청             |
| GET    | `/api/groups/{group_id}/join-requests`              | 모임장의 대기 중 가입 신청 목록 조회 |
| PATCH  | `/api/groups/{group_id}/join-requests/{request_id}` | 모임장의 가입 신청 승인·거절      |
| GET    | `/api/groups/{group_id}/members`                    | 소속 회원 목록 조회           |
| GET    | `/api/me/memberships`                               | 내 활성 동호회 소속 목록 조회     |
| DELETE | `/api/groups/{group_id}/memberships/me`             | 본인의 동호회 탈퇴            |


### 주변 모임 검색


| 메서드 | 경로                     | 설명                    |
| --- | ---------------------- | --------------------- |
| GET | `/api/search/groups`   | 기준 지역과 주변 지역의 동호회 검색  |
| GET | `/api/search/meetings` | 기준 지역과 주변 지역의 번개모임 검색 |


### 일정·참가 신청


| 메서드    | 경로                                                           | 설명                     |
| ------ | ------------------------------------------------------------ | ---------------------- |
| GET    | `/api/meetings`                                              | 열람 가능한 일정 목록·조건별 조회    |
| POST   | `/api/meetings`                                              | 동호회에 속하지 않는 독립 일정 생성   |
| POST   | `/api/groups/{group_id}/meetings`                            | 모임장의 동호회 일정 생성         |
| GET    | `/api/meetings/{meeting_id}`                                 | 일정 상세 조회               |
| PATCH  | `/api/meetings/{meeting_id}`                                 | 일정 정보·모집 상태 수정 및 일정 취소 |
| GET    | `/api/seniors/{senior_id}/meeting-recommendations`           | 본인에게 추천하는 일정 조회        |
| POST   | `/api/meetings/{meeting_id}/registrations`                   | 일정 참가 신청               |
| DELETE | `/api/meetings/{meeting_id}/registrations/{registration_id}` | 참가 신청 취소               |
| GET    | `/api/seniors/{senior_id}/registrations`                     | 본인의 참가 신청 내역 조회        |
| GET    | `/api/meetings/{meeting_id}/registrations`                   | 일정 관리 주체의 참가 신청 목록 조회  |


### 게시글·댓글·답글


| 메서드    | 경로                                    | 설명            |
| ------ | ------------------------------------- | ------------- |
| GET    | `/api/groups/{group_id}/posts`        | 동호회 게시글 목록 조회 |
| POST   | `/api/groups/{group_id}/posts`        | 동호회 게시글 작성    |
| GET    | `/api/posts/{post_id}`                | 게시글 상세 조회     |
| PATCH  | `/api/posts/{post_id}`                | 본인 게시글 수정     |
| DELETE | `/api/posts/{post_id}`                | 게시글 삭제        |
| GET    | `/api/posts/{post_id}/comments`       | 게시글 댓글 목록 조회  |
| POST   | `/api/posts/{post_id}/comments`       | 게시글 댓글 작성     |
| GET    | `/api/meetings/{meeting_id}/comments` | 일정 댓글 목록 조회   |
| POST   | `/api/meetings/{meeting_id}/comments` | 일정 댓글 작성      |
| GET    | `/api/comments/{comment_id}/replies`  | 댓글의 답글 목록 조회  |
| POST   | `/api/comments/{comment_id}/replies`  | 댓글에 답글 작성     |
| PATCH  | `/api/comments/{comment_id}`          | 본인 댓글·답글 수정   |
| DELETE | `/api/comments/{comment_id}`          | 댓글·답글 삭제      |


### 동호회 응원


| 메서드    | 경로                                                          | 설명                         |
| ------ | ----------------------------------------------------------- | -------------------------- |
| POST   | `/api/meetings/{meeting_id}/encouragements`                 | 같은 일정의 자격을 충족한 회원에게 응원 작성  |
| PUT    | `/api/encouragements/{message_id}`                          | 작성 기한 내 본인의 응원 태그·메시지 수정   |
| DELETE | `/api/encouragements/{message_id}`                          | 본인이 작성한 응원 삭제              |
| GET    | `/api/groups/{group_id}/me/encouragements`                  | 해당 동호회에서 내가 받은 응원·태그 집계 조회 |
| GET    | `/api/groups/{group_id}/members/{senior_id}/encouragements` | 같은 동호회 회원이 받은 응원·태그 집계 조회  |


### 활동 칭호·푸시 알림


| 메서드    | 경로                                           | 설명                         |
| ------ | -------------------------------------------- | -------------------------- |
| GET    | `/api/me/memberships/{membership_id}/titles` | 현재 가입 기간에 획득한 활동 칭호 목록 조회  |
| PUT    | `/api/me/push-token`                         | 현재 로그인 세션의 FCM 기기 토큰 등록·갱신 |
| DELETE | `/api/me/push-token`                         | 현재 로그인 세션의 푸시 수신 등록 해제     |


### 서버 상태


| 메서드 | 경로                  | 설명                  |
| --- | ------------------- | ------------------- |
| GET | `/api/health`       | API 서버 동작 상태 확인     |
| GET | `/api/health/ready` | API 서버와 DB 연결 상태 확인 |


## 개발·운영 환경

### 애플리케이션 스택


| 스택         | 버전      | 용도          |
| ---------- | ------- | ----------- |
| Python     | 3.12    | 애플리케이션 실행   |
| uv         | 0.13.8  | 가상환경·의존성 관리 |
| FastAPI    | 0.163.1 | API 프레임워크   |
| PostgreSQL | 17      | 관계형 데이터베이스  |
| SQLAlchemy | 2.1.8   | ORM·DB 접근   |
| Alembic    | 1.20.1  | DB 마이그레이션   |


### 로컬 개발환경과 GCP 운영환경


| 항목        | 로컬 개발환경                        | GCP 운영 환경                                  |
| --------- | ------------------------------ | ------------------------------------------ |
| 호스트 OS    | Windows 11                     | Debian 13 (trixie)                         |
| 서버        | 개발자 PC                         | Compute Engine VM 1대, `e2-medium`          |
| 명령 실행 환경  | PowerShell                     | SSH 접속 후 Bash                              |
| 애플리케이션 실행 | Docker                         | Docker                                     |
| 데이터베이스    | Docker의 PostgreSQL 17          | Cloud SQL for PostgreSQL, 버전 미확인           |
| DB 연결     | `127.0.0.1` 또는 Compose 내부 `db` | Cloud SQL<br>Cloud SQL Auth Proxy `2.28.0` |
| 외부 요청 경로  | `127.0.0.1:8000`               | Nginx (`stable-alpine` 태그) 경유              |
| HTTPS     | 로컬 HTTP 사용                     | Cloudflare Quick Tunnel을 사용한 임시 HTTPS 주소   |


 [Dockerfile](Dockerfile) 참고.



## 소스 코드 구조

```text
siniear-service/
├── app/
│   ├── main.py              # FastAPI 생성·시작 설정
│   ├── api/                 # /api 라우터 등록, 공통 의존성, 상태 확인
│   ├── core/                # 환경 설정, 오류, 멱등키, 페이지네이션
│   ├── db/
│   │   ├── models/          # SQLAlchemy 테이블 모델
│   │   ├── base.py          # ORM 공통 기반
│   │   └── session.py       # DB 연결과 세션
│   ├── modules/             # 기능별 API와 업무 로직
│   │   ├── auth/            # 카카오 로그인, 인증, 세션, 푸시 토큰
│   │   ├── seniors/         # 회원 프로필, 사진, 탈퇴
│   │   ├── interviews/      # AI 인터뷰와 프로필·명함 확정
│   │   ├── cards/           # 명함, 교환, 받은 명함첩
│   │   ├── groups/          # 동호회, 가입 심사, 활동 칭호
│   │   ├── meetings/        # 일정, 참가 신청·취소
│   │   ├── community/       # 게시글·댓글·답글, 응원 메시지
│   │   └── search/          # 지역 기반 검색과 시군구 기준표
│   ├── integrations/        # Gemini, 카카오, FCM 외부 연동
│   └── workers/             # 칭호 푸시 발송, 일정 상태 갱신
├── migrations/versions/     # Alembic DB 변경 이력
├── scripts/                 # 개발 계정 생성, 인터뷰 실험·평가 도구
├── tests/
│   ├── unit/                # 단위 테스트
│   └── integration/         # PostgreSQL 기반 API·동시성 테스트
├── .env.example             # 환경 변수 예제
├── pyproject.toml           # 의존성, Ruff·pytest 설정
├── uv.lock                  # 고정된 의존성 버전
├── alembic.ini              # 마이그레이션 설정
├── Dockerfile               # 개발·런타임 이미지
└── compose.yaml             # DB·API·선택적 푸시 작업자 구성
```



## 실행 명령어

### 1. 최신 소스 받기

Clone Github repository

```powershell
git clone https://github.com/CreatePath/siniear-service.git
cd siniear-service
```



Git pull (이미 repository를 clone 받은 경우)

```powershell
cd siniear-service
git pull --ff-only
```

로컬 수정은 먼저 커밋하거나 별도로 보관한다. `--ff-only`는 로컬과 원격 이력이 갈라졌을 때 자동 병합하지 않고 중단한다.



### 2. Python과 가상환경 준비

```powershell
uv python install 3.12
uv venv --python 3.12
uv sync --locked
```

### 3. 환경 변수 설정

`.env.example` 을 참고하여 `.env` 파일 작성.

### 4. DB 실행과 마이그레이션

```powershell
docker compose up -d --wait --wait-timeout 120 db
uv run --locked alembic upgrade head
```

PostgreSQL 컨테이너만 실행하고 준비될 때까지 기다린 후, `migrations/versions/`의 미적용 변경을 순서대로 실행해 DB 구조를 현재 코드에 맞게 수정.

DB 데이터는 `postgres-data` 볼륨에 보관.

### 5. 로컬에서 서버 실행

```powershell
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```


| 주소                                                                               | 용도                     |
| -------------------------------------------------------------------------------- | ---------------------- |
| [http://127.0.0.1:8000/api/docs](http://127.0.0.1:8000/api/docs)                 | Swagger UI에서 API 확인·호출 |
| [http://127.0.0.1:8000/api/openapi.json](http://127.0.0.1:8000/api/openapi.json) | 실행 중인 코드의 OpenAPI 명세   |
| [http://127.0.0.1:8000/api/health/ready](http://127.0.0.1:8000/api/health/ready) | 서버와 DB 연결 상태 확인        |


## Docker Container 실행

```powershell
docker compose up --build --detach --wait --wait-timeout 120 service
docker compose exec service alembic upgrade head
docker compose ps
```
