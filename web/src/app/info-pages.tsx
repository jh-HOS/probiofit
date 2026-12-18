import type { ReactNode } from "react";
import { CONTACT_EMAIL, KB_VERSION } from "../generated/kb-meta";

// 이용 안내(SESSION_PLAN G7, PRD 부록 C.1 P0 이용 안내, §6.3, OQ-06).
// 별도 라우트가 아니라 "/" 안의 인앱 뷰다(AC-1.3c: 추가 요청 없음, NFR-1 선로딩 유지).
// 선정 기준(F-6 중립성 공개)은 제품 매칭 ON 빌드에만 있다(selection-criteria.tsx, OFF면 번들에서 제외).
// 문구는 금칙어 lint(scripts/copy-lint.mjs) 대상이다. 법적 문안 확정은 카피 리뷰(G12, R1).

export type InfoPage = { id: string; title: string; Body: () => ReactNode };

/** §6.2 목적 문구. */
export const PURPOSE = "일상 건강관리를 위한 균주 연구 정보 제공";
/** §6.3·OQ-06 AI 기본법 고지. */
export const AI_NOTICE =
  "지식베이스 큐레이션에 AI 보조 도구를 쓰고, 모든 내용은 사람이 검수합니다.";
/** §6.3 오류 신고 안내. */
export const NO_HEALTH_INFO =
  "문의 메일에 나이, 질환, 복용 중인 약, 임신 여부 같은 건강정보를 적지 마세요.";

function About() {
  return (
    <>
      <p>
        ProBio Fit은 <strong>{PURPOSE}</strong> 서비스입니다. 고른 관심 영역과
        식품의약품안전처가 인정한 기능성이 맞는 프로바이오틱스 균주와 종을 균주
        먼저, 같은 단계 안에서는 이름 순으로 보여 주고, 인정번호와 인정 문구,
        주의 안내를 함께 보여 줍니다. 근거 등급은 매기지 않습니다.
      </p>
      <h3>하지 않는 일</h3>
      <p>
        건강 상태를 판정하거나 복용량, 복용 중인 약의 변경을 안내하지 않습니다.
        입력한 약과 상태에 따라서는 주의 안내만 보여 줍니다. 식약처 인정은
        개인의 건강 결과를 약속하지 않습니다. 건강 상태가 걱정되면 의사·약사와
        상담하세요.
      </p>
      <h3>출처</h3>
      <ul>
        <li>
          기능성 인정: 식품의약품안전처 고시형 원료와 개별인정형 원료 자료
        </li>
        <li>주의 안내: 각 경고 옆에 출처를 표시합니다</li>
      </ul>
      <h3>AI 사용 고지</h3>
      <p data-ai-notice>{AI_NOTICE}</p>
      <p className="muted">적용 지식베이스 버전: {KB_VERSION}</p>
    </>
  );
}

function Privacy() {
  return (
    <>
      <h3>수집하는 정보</h3>
      <p data-no-collection>
        서비스 화면에 입력한 조건은 수집하지 않습니다. 나이·성별·관심 영역·복용
        중인 약 같은 조건은 이 기기의 브라우저 메모리에서만 계산에 쓰이고
        어디에도 전송되지 않습니다.
      </p>
      <h3>저장</h3>
      <p>
        창을 닫거나 "처음으로"를 누르면 입력이 사라집니다. 운영 상태를 확인할 수
        없을 때를 대비해 마지막으로 확인한 운영 제한과 공지만 브라우저에
        저장합니다. 쿠키는 쓰지 않습니다.
      </p>
      <h3>네트워크와 기록</h3>
      <p>
        화면과 데이터는 입력 전에 모두 받아 둡니다. 입력한 뒤에는 요청을 보내지
        않으므로 호스팅 서버의 접근 기록에도 입력이 남지 않습니다. 사용자가 직접
        외부 링크를 열 때만 그 사이트로 이동합니다.
      </p>
      <h3>분석 도구와 제3자 제공</h3>
      <p>
        분석 도구, 이벤트 추적, 오류 추적, 광고, 제3자 스크립트를 쓰지 않습니다.
        호스팅 서비스의 페이지 요청 통계만 봅니다. 입력은 외부 AI 서비스를
        포함해 누구에게도 제공하지 않습니다.
      </p>
      <h3>서비스 이용과 이메일 문의</h3>
      <p>
        서비스 화면의 입력에 대해서는 별도 동의를 받지 않습니다. 이메일로
        문의하면 보낸 주소와 내용은 답변하는 데에만 씁니다.
      </p>
    </>
  );
}

function Contact() {
  return (
    <>
      <p>오류 신고와 문의는 이메일로 받습니다.</p>
      {CONTACT_EMAIL ? (
        <p>
          <a href={`mailto:${CONTACT_EMAIL}`} data-contact-email>
            {CONTACT_EMAIL}
          </a>
        </p>
      ) : (
        <p data-contact-missing>문의 주소가 아직 정해지지 않았습니다.</p>
      )}
      <p>
        <strong data-no-health-info>{NO_HEALTH_INFO}</strong> 어떤 균주· 화면이
        이상한지만 적어 주세요(예: 균주 이름, 인정번호, 지식베이스 버전{" "}
        {KB_VERSION}).
      </p>
    </>
  );
}

export const INFO_PAGES: InfoPage[] = [
  { id: "about", title: "서비스 소개", Body: About },
  { id: "privacy", title: "개인정보 처리방침", Body: Privacy },
  { id: "contact", title: "문의", Body: Contact },
];
