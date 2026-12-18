# ProBio Fit (프로바이오 핏)

내 관심 건강 영역에 맞는 프로바이오틱스 균주를 **식약처 인정 정보**를 기준으로 비교해 보여 주는 정보 서비스입니다.

- 웹: https://probiofit.vercel.app
- 진단·치료·복약 지도는 하지 않습니다. 참고용 정보입니다.

## 무엇을 하나

| 문제 | ProBio Fit의 대응 |
|---|---|
| 제품이 많고 균주 구성·표기가 제각각이라 비교가 어렵다 | 균주 단위로 나누어 식약처 인정 내용을 카드로 보여 준다 |
| 고시형(종 수준)과 개별인정형(원료·균주 수준)을 구분하기 어렵다 | 인정 유형과 수준을 라벨로 구분한다 |
| 2021년 Lactobacillus 학명 재분류로 이름이 서로 다르다 | 구·신 학명을 매핑한다 |
| 면역저하자 등 주의 정보가 잘 보이지 않는다 | 안전 규칙을 추천보다 먼저 적용한다 |

- 건강 입력은 브라우저 안에서만 처리합니다. 서버로 보내거나 저장하지 않습니다.
- 지식 베이스(KB)는 식약처 개별인정 원료와 고시형 19종만 담습니다.

## 구조

| 폴더 | 내용 |
|---|---|
| `engine/` | TypeScript 순수 추천 엔진(웹·앱 공용) |
| `web/` | Next.js 정적 웹(`output: 'export'`) |
| `admin/` | 관리자 대시보드(localhost 전용) |
| `backend/` | FastAPI 큐레이션 API·공공데이터 수집·KB 발행 파이프라인(localhost 전용) |
| `mobile/` | iOS·Android WebView 래퍼(Capacitor) |
| `kb/` | 공개 `kb.json` 스키마·예제·발행본 |
| `eval/` | 오프라인 분류·평가 실험 |
| `docs/` | PRD(`docs/probiofit-prd.md`), 세션 계획, 발표자료·사용설명서 |

## 시작하기

필요: Node.js 24(`.nvmrc`), Python 3.12, [uv](https://docs.astral.sh/uv/)

```bash
npm ci
uv sync --locked

# 검사
npm run lint && npm run typecheck && npm test
uv run ruff check . && uv run pytest

# 웹 정적 빌드(산출물 web/out/, 기본은 예제 KB)
npm run build -w web
```

백엔드 수집·발행 명령과 DB 설정은 `CLAUDE.md`의 명령 목록과 `.env.example`을 참고하세요. 공공데이터 API 키 등 비밀값은 `.env`에 두고 커밋하지 않습니다.

## 데이터 출처

식품의약품안전처·식품안전나라 공공데이터(건강기능식품 개별인정·고시형 원료, 품목제조신고)를 사용합니다. 이 데이터에는 저장소 라이선스가 적용되지 않으며 원 제공처의 이용 조건을 따릅니다.

## 라이선스

- 코드: [MIT](LICENSE)
- 문서·기획·디자인: CC BY 4.0
- 범위와 제3자 데이터 예외: [LICENSE-DOCS.md](LICENSE-DOCS.md)
