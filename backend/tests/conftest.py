"""DB 테스트 공용 fixture.

PROBIOFIT_TEST_ADMIN_URL(관리 DB URL, 예: postgresql+psycopg://postgres@localhost/postgres)이
없으면 DB 테스트는 건너뛴다. CI는 이 값을 넣어 항상 실행한다.
"""

import os
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

ADMIN_URL = os.environ.get("PROBIOFIT_TEST_ADMIN_URL")
INI = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.fixture(scope="module")
def db_url():
    """모듈마다 빈 임시 DB를 만들고 끝나면 지운다."""
    if not ADMIN_URL:
        pytest.skip("PROBIOFIT_TEST_ADMIN_URL 없음")
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    name = f"probiofit_test_{uuid.uuid4().hex[:8]}"
    with admin.connect() as c:
        c.execute(sa.text(f'CREATE DATABASE "{name}"'))
    yield sa.make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as c:
        c.execute(sa.text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="module")
def alembic_cfg(db_url):
    cfg = Config(str(INI))
    cfg.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))
    return cfg


@pytest.fixture
def head_conn(db_url, alembic_cfg):
    """head까지 올린 DB의 연결. 테스트가 끝나면 롤백한다."""
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    with eng.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()
    eng.dispose()


@pytest.fixture
def rejects():
    """sql이 DB 오류로 거절되는지 확인하는 함수(savepoint로 트랜잭션 유지)."""

    def check(conn, sql: str, **params) -> str:
        sp = conn.begin_nested()
        with pytest.raises(sa.exc.DBAPIError) as err:
            conn.execute(sa.text(sql), params)
        sp.rollback()
        return str(err.value)

    return check
