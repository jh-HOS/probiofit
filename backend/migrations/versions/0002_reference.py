"""균주·문헌·인정·제품·보조 원천(PRD 부록 A). 열거값은 kb/schema와 같다.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE species_mapping (
    old_name     text PRIMARY KEY,
    current_name text NOT NULL,
    source       text NOT NULL
);

-- studied_in_pregnancy는 저장하지 않는다(evidence_link에서 파생).
CREATE TABLE strain (
    id                        text PRIMARY KEY CHECK (id ~ '^[a-z0-9][a-z0-9_-]{0,63}$'),
    genus                     text NOT NULL CHECK (genus ~ '^[A-Z][a-z]+$'),
    species                   text NOT NULL CHECK (species ~ '^[a-z]+$'),
    subspecies                text CHECK (subspecies ~ '^[a-z]+$'),
    strain_designation        text CHECK (length(strain_designation) BETWEEN 1 AND 64),
    culture_collection_tokens text[] NOT NULL DEFAULT '{}',
    former_names              text[] NOT NULL DEFAULT '{}',
    display_name              text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 160),
    kb_status                 text NOT NULL DEFAULT 'candidate'
                              CHECK (kb_status IN ('candidate', 'verified')),
    contraindication_flags    text[] NOT NULL DEFAULT '{}'
                              CHECK (contraindication_flags <@ ARRAY['yeast']::text[])
);

-- 초록 필드는 두지 않는다.
CREATE TABLE publication (
    pmid         text PRIMARY KEY CHECK (pmid ~ '^[1-9][0-9]{0,8}$'),
    title        text NOT NULL,
    journal      text NOT NULL,
    year         integer NOT NULL CHECK (year BETWEEN 1950 AND 2100),
    doi          text CHECK (doi ~ '^10\.\S+$'),
    design       text NOT NULL CHECK (design IN
                 ('rct', 'sr_ma', 'non_randomized', 'observational', 'animal_in_vitro')),
    n_randomized integer CHECK (n_randomized >= 0),
    population   text NOT NULL,
    sponsor_type text NOT NULL DEFAULT 'unknown' CHECK (sponsor_type IN
                 ('industry_single', 'industry_multi', 'independent', 'unknown'))
);

-- type: notified = 고시형, individual = 개별인정형
CREATE TABLE approval (
    id                text PRIMARY KEY CHECK (id ~ '^[a-z0-9][a-z0-9_-]{0,63}$'),
    type              text NOT NULL CHECK (type IN ('notified', 'individual')),
    recognition_no    text,
    ingredient_name   text NOT NULL,
    function_text_raw text,
    caution_text_raw  text,
    level             text NOT NULL CHECK (level IN ('species', 'ingredient')),
    source            text NOT NULL CHECK (source IN ('i0040', 'mfds_code'))
);

CREATE TABLE approval_strain (
    approval_id text NOT NULL REFERENCES approval (id) ON DELETE CASCADE,
    strain_id   text NOT NULL REFERENCES strain (id),
    link_basis  text NOT NULL,
    PRIMARY KEY (approval_id, strain_id)
);

CREATE TABLE product (
    report_no               text PRIMARY KEY CHECK (report_no ~ '^[0-9-]{6,32}$'),
    name                    text NOT NULL,
    company                 text NOT NULL,
    raw_material_text       text,
    chng_dt                 date NOT NULL,
    source                  text NOT NULL DEFAULT 'C003' CHECK (source IN ('C003', 'manual')),
    strain_id_token_present boolean NOT NULL
);

-- 백엔드 전용, KB 미배포, 경고 출처로 인용 금지.
CREATE TABLE med_category_map (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    med_category    text NOT NULL,
    ingredient_name text NOT NULL,
    ingredient_code text,
    source          text NOT NULL DEFAULT 'team' CHECK (source IN ('team', 'DUR')),
    source_row_id   text,
    UNIQUE (med_category, ingredient_name)
);

-- 팀 작성 요약. 본문 복사 금지, 인용은 1문장 이하.
CREATE TABLE nih_ods_note (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    section           text NOT NULL,
    topic             text NOT NULL,
    team_summary      text NOT NULL,
    quoted_sentence   text CHECK (length(quoted_sentence) <= 300),
    source_url        text NOT NULL CHECK (source_url ~ '^https://'),
    page_updated_date date,
    checked_at        date NOT NULL
);
"""

DOWNGRADE = """
DROP TABLE nih_ods_note;
DROP TABLE med_category_map;
DROP TABLE product;
DROP TABLE approval_strain;
DROP TABLE approval;
DROP TABLE publication;
DROP TABLE strain;
DROP TABLE species_mapping;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
