-- Internal product research snapshot. Public KB publication requires separate review.
-- Run with PostgreSQL. All dates are in Korea time.
BEGIN;

CREATE TABLE IF NOT EXISTS retail_candidate (
    product_id TEXT PRIMARY KEY,
    product_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS retail_source_snapshot (
    source_id TEXT NOT NULL,
    checked_on DATE NOT NULL,
    platform TEXT NOT NULL,
    evidence_url TEXT NOT NULL,
    evidence_type TEXT NOT NULL CHECK (evidence_type IN (
        'third_party_search_rank', 'weekly_purchase_rank', 'category_popularity_rank',
        'platform_award', 'third_party_listing', 'unavailable'
    )),
    source_date DATE,
    notes TEXT NOT NULL,
    PRIMARY KEY (source_id, checked_on)
);

CREATE TABLE IF NOT EXISTS retail_product_observation (
    source_id TEXT NOT NULL,
    checked_on DATE NOT NULL,
    product_id TEXT NOT NULL REFERENCES retail_candidate (product_id),
    position INTEGER CHECK (position > 0),
    listing_pack TEXT,
    PRIMARY KEY (source_id, checked_on, product_id),
    FOREIGN KEY (source_id, checked_on)
        REFERENCES retail_source_snapshot (source_id, checked_on)
);

CREATE TABLE IF NOT EXISTS retail_product_label (
    product_id TEXT NOT NULL REFERENCES retail_candidate (product_id),
    organism TEXT NOT NULL,
    strain_code TEXT,
    label_text TEXT NOT NULL,
    evidence_url TEXT NOT NULL,
    checked_on DATE NOT NULL,
    PRIMARY KEY (product_id, label_text, evidence_url, checked_on)
);

INSERT INTO retail_candidate (product_id, product_name) VALUES
    ('denps', '덴프스 덴마크 유산균 이야기 170mg 60캡슐'),
    ('bnr', '비에날씬 다이어트 유산균 400mg 60캡슐'),
    ('royal', '프리미엄로얄 킹 프리미엄 프로바이오틱스 생유산균 500mg 60캡슐'),
    ('gold', '락토핏 생유산균 골드 2g 50포 (리뉴얼)'),
    ('elena', '유한양행 엘레나 UREX 프로바이오틱스 170mg 60캡슐'),
    ('core', '락토핏 5X 생유산균 코어맥스 2g 60포'),
    ('esther', '여에스더 유산균 골드 Pro'),
    ('ds', '드시모네 캡슐 플러스 120캡슐'),
    ('fit', '고려은단 프로바이오틱스 유산균 스페셜핏 100억 30캡슐'),
    ('daiso-stick', '유한양행 장건강 생유산균 스틱 30포'),
    ('daiso-cap', '유한양행 장건강 생유산균 30캡슐'),
    ('daiso-bif', '유한양행 비피더스 생유산균 10캡슐'),
    ('daiso-res', '종근당 데일리와이즈 리스펙타 유산균 6포'),
    ('daiso-pororo', '안국약품 뽀로로 유산균 요구르트맛 30포')
ON CONFLICT DO NOTHING;

INSERT INTO retail_source_snapshot (source_id, platform, evidence_url, evidence_type, source_date, notes, checked_on) VALUES
    ('naver-search', '네이버', 'https://todayrank.kr/rank/price/%EC%9C%A0%EC%82%B0%EA%B7%A0', 'third_party_search_rank', '2026-11-16', '투데이랭크의 네이버 N가격비교 유산균 순위. 페이지 제목 기준일.', '2026-12-09'),
    ('naver-best', '네이버', 'https://snxbest.naver.com/product/best/buy?categoryId=50000006&periodType=WEEKLY&sortType=PRODUCT_BUY', 'weekly_purchase_rank', NULL, '네이버플러스 스토어 식품 전체 주간 구매 BEST.', '2026-12-09'),
    ('danawa', '다나와', 'https://prod.danawa.com/list/?cate=16242109', 'category_popularity_rank', NULL, '유산균 카테고리 인기상품순.', '2026-12-09'),
    ('coupang-award', '쿠팡', 'https://www.coupang.com/np/search?q=%EC%9C%A0%EC%82%B0%EA%B7%A0+%EC%B6%94%EC%B2%9C', 'platform_award', NULL, '건강식품 유산균 신상품 베스트. 매출·판매량 기준, 2026-01-01~2026-05-21. 공개 검색 색인 근거.', '2026-12-09'),
    ('coupang-search', '쿠팡', 'https://www.coupang.com/np/search?q=%EC%9C%A0%EC%82%B0%EA%B7%A0&sorter=saleCountDesc', 'unavailable', NULL, '유산균 판매량순 결과를 열지 못함.', '2026-12-09'),
    ('kakao', '카카오 선물하기', 'https://gift.kakao.com/search/result?query=%EC%9C%A0%EC%82%B0%EA%B7%A0', 'unavailable', NULL, '검색 결과에 접근하지 못해 상품과 순위를 확인할 수 없음.', '2026-12-09'),
    ('temu', '테무', 'https://www.temu.com/kr-en/high-content-----food-and-drug-administration-certified--orange-lactic-acid--200--probiotics-easy-consumption-recommended-for-middle-aged-men-women-and-parents-as-a-health-gift-----value-nutritional-supplement-g-604442791374048.html', 'unavailable', NULL, '검색 색인에 상품이 일부 노출되나 상품 상세와 판매 상태·순위 확인 불가.', '2026-12-09'),
    ('daiso', '다이소몰', 'https://yakdo.app/ko/articles/daiso-probiotics', 'third_party_listing', '2026-12-03', '다이소몰 상품 정보에 연결된 제3자 목록. 실시간 재고·판매량순 미확인.', '2026-12-09')
ON CONFLICT DO NOTHING;

INSERT INTO retail_product_observation (source_id, product_id, position, listing_pack, checked_on) VALUES
    ('naver-search', 'denps', 1, '60캡슐 × 5', '2026-12-09'),
    ('naver-search', 'bnr', 2, '60캡슐 × 3', '2026-12-09'),
    ('naver-search', 'royal', 3, '60캡슐 × 1', '2026-12-09'),
    ('naver-search', 'gold', 4, '50포 × 3', '2026-12-09'),
    ('naver-search', 'elena', 5, '60캡슐 × 1', '2026-12-09'),
    ('naver-best', 'esther', 55, NULL, '2026-12-09'),
    ('naver-best', 'ds', 56, '120캡슐 × 2', '2026-12-09'),
    ('naver-best', 'denps', 57, NULL, '2026-12-09'),
    ('naver-best', 'fit', 58, '30캡슐 × 3', '2026-12-09'),
    ('danawa', 'denps', 1, NULL, '2026-12-09'),
    ('danawa', 'gold', 2, NULL, '2026-12-09'),
    ('danawa', 'core', 3, NULL, '2026-12-09'),
    ('coupang-award', 'core', NULL, '60포 × 3', '2026-12-09'),
    ('daiso', 'daiso-stick', NULL, NULL, '2026-12-09'),
    ('daiso', 'daiso-cap', NULL, NULL, '2026-12-09'),
    ('daiso', 'daiso-bif', NULL, NULL, '2026-12-09'),
    ('daiso', 'daiso-res', NULL, NULL, '2026-12-09'),
    ('daiso', 'daiso-pororo', NULL, NULL, '2026-12-09')
ON CONFLICT DO NOTHING;

INSERT INTO retail_product_label (product_id, organism, strain_code, label_text, evidence_url, checked_on) VALUES
    ('denps', 'Lacticaseibacillus rhamnosus', 'LGG', 'Lacticaseibacillus rhamnosus(LGG®)', 'https://m.gsshop.com/prd/prd.gs?prdid=1038560211', '2026-12-09'),
    ('denps', 'Bifidobacterium animalis subsp. lactis', 'BB-12', 'Bifidobacterium animalis ssp. lactis(BB-12®)', 'https://m.gsshop.com/prd/prd.gs?prdid=1038560211', '2026-12-09'),
    ('bnr', 'Lactobacillus gasseri', 'BNR17', 'Lactobacillus gasseri BNR17®', 'https://www.acebiome.com/products-bnrthin', '2026-12-09'),
    ('elena', 'Limosilactobacillus reuteri', 'RC-14', '락토바실러스 루테리(RC-14)', 'https://www.yuhan.co.kr/products/list/?YPRD_IDX=2473&cid=179&mode=view', '2026-12-09'),
    ('elena', 'Lacticaseibacillus rhamnosus', 'GR-1', '락토바실러스 람노서스(GR-1)', 'https://www.yuhan.co.kr/products/list/?YPRD_IDX=2473&cid=179&mode=view', '2026-12-09'),
    ('gold', 'Lactiplantibacillus plantarum', NULL, '락티플란티바실러스 플란타럼', 'https://m.ssg.com/item/itemView.ssg?itemId=1000523480523', '2026-12-09'),
    ('gold', 'Streptococcus thermophilus', NULL, '스트렙토코커스 써모필러스', 'https://m.ssg.com/item/itemView.ssg?itemId=1000523480523', '2026-12-09'),
    ('gold', 'Bifidobacterium bifidum', NULL, '비피도박테리움 비피덤', 'https://m.ssg.com/item/itemView.ssg?itemId=1000523480523', '2026-12-09'),
    ('gold', 'Bifidobacterium animalis subsp. lactis', NULL, '비피도박테리움 애니멀리스 락티스', 'https://m.ssg.com/item/itemView.ssg?itemId=1000523480523', '2026-12-09'),
    ('gold', 'Limosilactobacillus fermentum', NULL, '리모실락티바실러스 퍼멘텀', 'https://m.ssg.com/item/itemView.ssg?itemId=1000523480523', '2026-12-09'),
    ('gold', 'Lactobacillus acidophilus', NULL, '락토바실러스 애시도필러스', 'https://m.ssg.com/item/itemView.ssg?itemId=1000523480523', '2026-12-09')
ON CONFLICT DO NOTHING;

COMMIT;
