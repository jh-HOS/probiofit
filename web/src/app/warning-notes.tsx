import type { OkResult, Warning } from "@probiofit/engine";

// 결과 화면 경고 표시(SESSION_PLAN G5, PRD F-5). 문구는 모두 엔진이 KB warnings에서 고른 그대로다.
// 위치: 결과 최상단 면책(AC-5.4) → SW-1 고정 배너 → SW-2~6 경고 → 결과 본문,
// 임신·수유면 균주 카드마다 PREG_NOTICE(P3: 카드 수 = 문구 수). HS 차단 결과에는 배너·SW가 없다.
// 출처(A-S3)는 제목만 글자로 보인다. 링크로 두면 AC-1.3c 고지보다 앞에 외부 링크가 생긴다.

/** AC-5.4. 차단·빈 결과를 포함해 결과 단계 상단에 항상 둔다. */
export const RESULT_DISCLAIMER =
  "이 정보는 진단·치료를 대신하지 않습니다. 증상이 계속되면 진료를 받으세요.";

function Source({ w }: { w: Warning }) {
  return (
    <span className="muted" data-warning-source>
      {" "}
      출처: {w.citation.title}
    </span>
  );
}

/** SW-1 고정 배너와 SW-2~6 경고. 해당 없으면 아무것도 그리지 않는다. */
export function SoftWarnings({ result }: { result: OkResult }) {
  const { banner, warnings } = result;
  return (
    <>
      {banner && (
        <div className="banner" role="note" data-banner={banner.rule_id}>
          <strong data-warning-text>{banner.text}</strong>
          <Source w={banner} />
        </div>
      )}
      {warnings.length > 0 && (
        <ul className="soft-warnings" data-soft-warnings>
          {warnings.map((w) => (
            <li key={w.id} data-warning={w.rule_id}>
              <span data-warning-text>{w.text}</span>
              <Source w={w} />
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** 임신·수유일 때 균주 카드마다 붙는 PREG_NOTICE. */
export function CardNotice({ notice }: { notice: Warning | null }) {
  if (!notice) return null;
  return (
    <p className="card-notice" data-card-notice>
      {notice.text}
    </p>
  );
}
