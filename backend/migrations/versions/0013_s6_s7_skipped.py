"""L-S6(NIH ODS)·L-S7(DUR) 확인 시도와 건너뜀 기록(SESSION_PLAN B11, PRD §4.1 S6·S7, §4.4).

둘 다 적재 권한을 확정하지 못해 ingest_allowed는 unverified로 둔다. 게이트(0004)는 S6~S10의
미확인 적재를 거부하므로 nih_ods_note·DUR 행은 만들지 않는다. PRD 대체안을 따른다:
경고 인용은 문헌으로만(R3), 약 카테고리는 팀 작성 매핑(B10)만.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-10
"""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

S6_NOTE = (
    "L-S6 2026-12-10 시도(B11), 미확인. 팩트시트·ODS 정책·NIH 웹 정책 페이지가 자동 접근에 "
    "HTTP 403을 돌려 공공 영역 여부·인용 조건을 읽지 못함(OQ-22 미해소). 사람이 브라우저로 "
    "확인하기 전까지 적재 금지, 경고 인용은 문헌으로만."
)
S7_NOTE = (
    "L-S7 2026-12-10 일부 확인(B11). data.go.kr 15059486 「식품의약품안전처_의약품안전사용서비스"
    "(DUR)품목정보」: 이용허락범위 제한 없음, 무료, REST API(JSON·XML)만, 요청 인자에 DUR성분코드. "
    "미확인: 활용신청 절차·개발계정 일 호출 한도·응답 성분 필드(OQ-23 미해소), 서비스 키 없음. "
    "DUR 보강 건너뜀, 팀 작성 매핑(B10)만 사용."
)

UPGRADE = f"""
UPDATE source_registry SET
    url = 'https://ods.od.nih.gov/factsheets/Probiotics-HealthProfessional/',
    terms_url = 'https://www.nih.gov/web-policies-notices',
    checked_by = 'B11', evidence_note = '{S6_NOTE}'
WHERE source_id = 'S6' AND ingest_allowed = 'unverified';
UPDATE source_registry SET
    url = 'https://apis.data.go.kr/1471000/DURPrdlstInfoService03',
    terms_url = 'https://www.data.go.kr/data/15059486/openapi.do',
    checked_at = DATE '2026-12-10', checked_by = 'B11', evidence_note = '{S7_NOTE}'
WHERE source_id = 'S7' AND ingest_allowed = 'unverified';
"""

DOWNGRADE = """
UPDATE source_registry SET url = NULL, terms_url = NULL, checked_at = NULL, checked_by = NULL,
    evidence_note = NULL
WHERE source_id IN ('S6', 'S7') AND checked_by = 'B11';
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
