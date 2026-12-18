# 시험셋 블라인드 라벨링

저장소 루트에서 실행한다. I1에서 저장한 PMID 배정표(`{"101":"test","102":"dev"}`)를 `splits.json`으로 사용한다. `catalog.json`은 PMID별 링크 문맥을 제공한다.

```json
{
  "101": {
    "links": { "link-a": { "strain": "strain-a", "domain": "domain-a" } }
  }
}
```

```powershell
uv run --locked python -m probiofit_eval.blind_labeling prepare --splits splits.json --catalog catalog.json --pmid 101 --out task-101.json
```

두 평가자에게 `task-101.json`을 각각 전달한다. 각 평가자는 PMID로 원문을 찾아 독립적으로 필드 값을 입력한다. 작업 파일에는 PMID, 시험셋 구분, 링크별 균주와 도메인만 담긴다. 아래 형식으로 각자의 라벨 파일을 작성하며, 모든 작업 링크의 값이 필요하다.

```json
{
  "publication": {
    "design": "rct",
    "n_randomized": "unknown",
    "population_age_min": "unknown",
    "population_age_max": "unknown",
    "population_sex": "unknown",
    "pregnancy": "unmentioned",
    "sponsor_type": "unknown"
  },
  "links": {
    "link-a": {
      "strain_specificity": "strain",
      "outcome_level": "primary",
      "direction": "unknown"
    }
  }
}
```

필드별 허용 값은 [분류 필드 정의](src/probiofit_eval/evidence_fields.py)에 있다. 평가자는 자신의 라벨만 제출하고, 두 제출을 모은 뒤 별도 조정자가 같은 형식으로 최종 라벨을 작성한다.

```powershell
uv run --locked python -m probiofit_eval.blind_labeling submit --task task-101.json --reviewer A --labels labels-a.json --attest-blind --out review-a.json
uv run --locked python -m probiofit_eval.blind_labeling submit --task task-101.json --reviewer B --labels labels-b.json --attest-blind --out review-b.json
uv run --locked python -m probiofit_eval.blind_labeling adjudicate --splits splits.json --task task-101.json --first review-a.json --second review-b.json --adjudicator R2 --labels labels-final.json --out gold-101.json
```

골드 파일의 `reviews`에 조정 전 두 값이 각각 보존되고, `labels`에는 최종 값이 들어간다. 도구는 기존 출력 파일을 덮어쓰지 않는다. 평가자별 작업 공간과 제출 파일 공유는 운영자가 관리하며, 블라인드 여부는 평가자가 제출 시 확인한다.

## M02 오프라인 평가

첫 시험셋 실행 전 I1 배정표와 실제 few-shot·튜닝 기록에서 PMID 매니페스트를 만든다. 예를 들어 `{"dev":["201"],"test":["101","102"],"few_shot":[],"tuned":["201"]}`처럼 네 목록을 모두 적는다. 실행할 모델과 프롬프트·스키마 파일을 지정해 D15 동결 기록을 생성한다.

```powershell
uv run --locked python -m probiofit_eval.test_gate --manifest pmids.json --model MODEL_ID --prompt prompt.txt --schema output-schema.json --out baseline-freeze.json
```

예측 실행기는 `run_test_experiment`에 초록 로딩과 모델 호출을 포함한 예측 콜백을 전달한다. 검사를 통과하면 콜백에는 해시를 계산한 설정 바이트와 요청 PMID가 전달된다. 반환된 D15 기록 세 개를 실행 순서대로 보관한다. 설정이 달라진 실행은 동결 이후에 `exploratory=True`로 실행하며, 채점 결과에도 탐색 표시가 붙는다.

I3 골드 파일과 동일한 설정으로 실행한 예측 파일 3개를 실행 순서대로 넘긴다. 각 예측 파일은 PMID를 키로, 골드의 `labels`와 같은 구조의 예측을 값으로 가진 JSON 객체다. 구조화 출력이 실패한 PMID는 값에 `null`을 적는다. 세 파일 모두 골드와 정확히 같은 PMID를 포함해야 한다.

```powershell
uv run --locked python -m probiofit_eval.evaluation --manifest pmids.json --freeze baseline-freeze.json --run-records d15-1.json d15-2.json d15-3.json --gold gold-101.json gold-102.json --predictions run-1.json run-2.json run-3.json
```

표준 출력의 JSON은 D15 `metrics`에 넣을 수 있다. 정확도에서 구조 실패는 오답으로, 안정성에서는 불일치로 집계한다. 누락·환각은 유효한 예측에서만 센다. 환각률이 `null`이면 골드 `unknown` 분모가 10건 미만이라 판정 불가다. 전체 정확도 신뢰구간은 고정 시드 42로 PMID 묶음을 2,000회 복원 추출한 백분위 구간이다.

오류 원인을 기록하려면 `--errors`에 `[{"repeat":1,"pmid":"101","field":"design","cause":"insufficient_abstract"}]` 형태의 검수 파일을 넘긴다. 링크 필드에는 `link_id`를 추가한다. 원인 값은 `insufficient_abstract`, `multi_arm_confusion`, `subgroup_n_confusion`, `taxonomic_reclassification`, `other`다. 검수 원인이 없는 오답은 미분류로 남긴다.

개발셋 라벨링 시간은 선택적으로 `--labeling-times`에 `{"with_suggestion":{"201":12},"without_suggestion":{"202":19}}`처럼 PMID별 초 단위로 전달한다.

## M01 검색식 평가

`evidence-links.json`에는 같은 평가 범위의 근거 링크를 JSON 배열로 넣는다. 각 링크에서 `pmid`와 `provenance`를 읽는다. `screening.json`에는 검색 결과 전체의 D16 판정 행을 JSON 배열로 넣는다. 검색 결과가 0건인 검색식은 `--query-hash`로 추가할 수 있다.

```powershell
uv run --locked python -X utf8 -m probiofit_eval.search_evaluation --evidence-links evidence-links.json --screening-log screening.json
```

표는 검색식 해시별로 출력한다. 기준 집합은 `wgo_seed`, `manual`, `nih_ods` 링크가 하나 이상 있는 고유 PMID다. 재현율은 이 기준 PMID가 검색 결과에 나타난 비율이며 후속 포함·제외 판정과 독립적으로 집계한다. 정밀도는 포함 수를 스크리닝 제목 수로 나눈 값이고, 부담은 포함 1편당 확인한 제목 수다. 기준 PMID가 10편 미만인 재현율과 분모가 0인 지표는 판정 불가로 표시한다.
