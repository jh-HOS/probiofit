"""큐레이션·후보·경고·스냅숏(PRD 부록 A, §4.2). 후보 테이블은 status로 검수한다.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

STATUS = "text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected'))"
DOMAIN = "text NOT NULL CHECK (domain IN ('D1', 'D2', 'D3', 'D4'))"
GRADE_VALUE = "('A', 'B', 'C', 'insufficient')"
SEMVER = r"'^\d+\.\d+\.\d+$'"
RUBRIC = r"'^\d+\.\d+$'"

UPGRADE = rf"""
-- strain ↔ publication M:N. provenance 필수.
CREATE TABLE evidence_link (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    strain_id           text NOT NULL REFERENCES strain (id),
    pmid                text NOT NULL REFERENCES publication (pmid),
    domain              {DOMAIN},
    strain_specificity  text NOT NULL CHECK (strain_specificity IN ('strain', 'species', 'multi')),
    direction           text NOT NULL CHECK (direction IN
                        ('benefit', 'no_effect', 'harm', 'mixed')),
    outcome_level       text NOT NULL CHECK (outcome_level IN
                        ('primary', 'secondary', 'surrogate', 'unrelated')),
    population_age_min  integer CHECK (population_age_min BETWEEN 0 AND 120),
    population_age_max  integer CHECK (population_age_max BETWEEN 0 AND 120),
    population_sex      text NOT NULL DEFAULT 'unknown'
                        CHECK (population_sex IN ('male', 'female', 'both', 'unknown')),
    population_pregnant boolean NOT NULL,
    provenance          text NOT NULL CHECK (provenance IN
                        ('manual', 'wgo_seed', 'pubmed_search', 'nih_ods')),
    status              {STATUS},
    UNIQUE (strain_id, pmid, domain),
    CHECK (population_age_min IS NULL OR population_age_max IS NULL
           OR population_age_min <= population_age_max)
);

-- append-only. 최신만 is_current. 평가자 2인, 조정자는 평가자가 아니다.
CREATE TABLE grade (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    strain_id           text NOT NULL REFERENCES strain (id),
    domain              {DOMAIN},
    criterion_grades    jsonb NOT NULL CHECK (criterion_grades ?& ARRAY
                        ['design', 'sample_size', 'consistency', 'relevance', 'specificity',
                         'population']),
    final_grade         text NOT NULL CHECK (final_grade IN {GRADE_VALUE}),
    caps_applied        text[] NOT NULL DEFAULT '{{}}' CHECK (caps_applied <@ ARRAY
                        ['species_only', 'multi_strain', 'opposing_rct',
                         'accession_unverified']::text[]),
    grader_ids          text[] NOT NULL CHECK (cardinality(grader_ids) = 2
                        AND grader_ids[1] <> grader_ids[2]),
    adjudicator_id      text CHECK (adjudicator_id <> ALL (grader_ids)),
    rubric_version      text NOT NULL CHECK (rubric_version ~ {RUBRIC}),
    kb_version          text NOT NULL CHECK (kb_version ~ {SEMVER}),
    llm_suggestion_hash text,
    graded_at           timestamptz NOT NULL DEFAULT now(),
    is_current          boolean NOT NULL DEFAULT true
);
CREATE UNIQUE INDEX grade_one_current ON grade (strain_id, domain) WHERE is_current;

CREATE FUNCTION grade_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'grade is append-only';
    END IF;
    IF (to_jsonb(NEW) - 'is_current') IS DISTINCT FROM (to_jsonb(OLD) - 'is_current') THEN
        RAISE EXCEPTION 'grade is append-only: only is_current may change';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER grade_append_only BEFORE UPDATE OR DELETE ON grade
    FOR EACH ROW EXECUTE FUNCTION grade_append_only();

-- pg_trgm 후보는 pending으로만 생성(B8). L3는 항상 비공개. KB에는 approved만.
CREATE TABLE product_strain_link (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id            text NOT NULL REFERENCES product (report_no),
    strain_id             text NOT NULL REFERENCES strain (id),
    match_level           text NOT NULL CHECK (match_level IN ('L1', 'L2', 'L3')),
    publishable           boolean NOT NULL DEFAULT false,
    manual_source_url     text CHECK (manual_source_url ~ '^https://'),
    matched_source_string text,
    source                text NOT NULL CHECK (source IN
                          ('C003_token', 'manual', 'trgm_candidate')),
    status                {STATUS},
    reviewer              text,
    reviewed_at           timestamptz,
    UNIQUE (product_id, strain_id),
    CHECK (match_level <> 'L3' OR NOT publishable),
    CHECK (match_level <> 'L1' OR source IN ('C003_token', 'manual')),
    CHECK (source <> 'manual' OR manual_source_url IS NOT NULL),
    CHECK (status = 'pending' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL))
);

-- source_ref는 백엔드 전용(필수). KB에는 citation_* 해석본만. DUR은 citation type 불가.
CREATE TABLE warning (
    id                   text PRIMARY KEY CHECK (id ~ '^[a-z0-9][a-z0-9_-]{{0,63}}$'),
    rule_id              text NOT NULL CHECK (rule_id ~ '^(AG|HS-[1-5]|SW-[1-6]|PREG_NOTICE)$'),
    text                 text NOT NULL CHECK (length(text) BETWEEN 1 AND 500),
    source_ref           text NOT NULL,
    version              integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    citation_type        text NOT NULL CHECK (citation_type IN
                         ('pubmed', 'mfds_code', 'i0040', 'nih_ods', 'team_policy')),
    citation_title       text NOT NULL,
    citation_url         text CHECK (citation_url ~ '^https://'),
    citation_checked_at  date NOT NULL,
    citation_attribution text NOT NULL CHECK (length(citation_attribution) BETWEEN 1 AND 200)
);

-- 후보만. grade와 외래키 없음(등급 복사 방지).
CREATE TABLE wgo_seed_row (
    id                      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    strain_text             text NOT NULL,
    normalized_strain_id    text REFERENCES strain (id),
    indication_text         text,
    mapped_domain           text NOT NULL DEFAULT 'none'
                            CHECK (mapped_domain IN ('D1', 'D2', 'D3', 'D4', 'none')),
    wgo_evidence_level_text text,
    cited_refs              text[] NOT NULL DEFAULT '{{}}',
    cited_pmids             text[] NOT NULL DEFAULT '{{}}',
    reviewer                text,
    status                  {STATUS}
);

-- 기록용. 기준본은 git의 kb.json.
CREATE TABLE kb_snapshot (
    kb_version            text PRIMARY KEY CHECK (kb_version ~ {SEMVER}),
    rubric_version        text NOT NULL CHECK (rubric_version ~ {RUBRIC}),
    sha256                text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{{64}}$'),
    published_at          timestamptz NOT NULL,
    git_commit            text NOT NULL CHECK (git_commit ~ '^[0-9a-f]{{40}}$'),
    feature_product_match boolean NOT NULL,
    included_grade_ids    bigint[] NOT NULL DEFAULT '{{}}',
    included_link_ids     bigint[] NOT NULL DEFAULT '{{}}'
);
"""

DOWNGRADE = """
DROP TABLE kb_snapshot;
DROP TABLE wgo_seed_row;
DROP TABLE warning;
DROP TABLE product_strain_link;
DROP TABLE grade;
DROP FUNCTION grade_append_only();
DROP TABLE evidence_link;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
