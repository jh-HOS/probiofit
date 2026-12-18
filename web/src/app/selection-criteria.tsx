import type { InfoPage } from "./info-pages";
import { NO_HEALTH_INFO } from "./info-pages";

// 선정 기준(SESSION_PLAN G7, PRD F-6 중립성 공개). 제품 매칭 ON 빌드에서만 import된다
// (src/generated/features.ts). OFF 빌드는 이 페이지를 빌드 단계에서 뺀다(F-6 "OFF일 때", check-export 7).
// 제품 섹션과 같은 위치 규칙: 관심 영역·질환 이름을 쓰지 않는다.

function SelectionCriteria() {
  return (
    <>
      <h3>출처</h3>
      <p>
        제품 정보는 식품의약품안전처 품목제조신고 공공데이터와, 제조사가 공개한
        라벨 자료를 사람이 확인한 기록만 씁니다. 쇼핑몰 정보는 쓰지 않습니다.
      </p>
      <h3>균주 카드 선정</h3>
      <p data-card-criteria>
        카드는 식품의약품안전처가 인정한 기능성이 선택한 관심 영역과 맞는 균주
        또는 종입니다. 개별인정 균주를 먼저, 종 수준 고시형을 다음에 두고 같은
        단계 안에서는 이름 순으로 둡니다. 근거 등급은 매기지 않습니다.
      </p>
      <h3>신뢰도 정의</h3>
      <ul>
        <li>
          L1 균주 일치: 신고 원재료의 균주 번호가 연구된 균주와 정확히 같거나,
          공개 자료로 사람이 확인했습니다.
        </li>
        <li>
          L2 종 일치: 같은 종이지만 연구된 균주와 같은 균주인지 확인되지
          않았습니다.
        </li>
        <li>
          신고 원재료에 균주 번호가 없고 사람이 확인하지 않은 제품에는 별도
          배지를 붙입니다. 실물 라벨에 대한 판단은 아닙니다.
        </li>
      </ul>
      <h3>정렬 규칙</h3>
      <p>
        L1을 먼저, L2를 다음에 두고 같은 단계 안에서는 제품명 순으로 둡니다.
        브랜드, 후원, 클릭 수는 순서에 반영하지 않습니다.
      </p>
      <h3>이해관계</h3>
      <p data-no-conflict>
        제조사·판매사로부터 대가를 받지 않으며, 구매·제휴 링크와 가격을 두지
        않습니다.
      </p>
      <h3>오류 신고</h3>
      <p>제품 정보가 틀렸다면 문의 메일로 알려 주세요. {NO_HEALTH_INFO}</p>
    </>
  );
}

export const SELECTION_PAGE: InfoPage = {
  id: "criteria",
  title: "선정 기준",
  Body: SelectionCriteria,
};
