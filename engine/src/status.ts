// 상태 파일 적용(SESSION_PLAN E4, PRD NFR-9·부록 C.3·F-6 롤백). 웹·앱이 시작할 때 입력 전에 한 번 읽은
// status.json을 빌드 제한과 합쳐 이번 세션의 운영 제한을 정한다. 순수 함수: 조회·저장은 화면(G·H) 몫.
// 끄기 전용: 상태 파일은 중지와 제품 끄기만 더할 수 있고, 빌드가 끈 것을 켤 수 없다.
// 형식은 kb/schema/status.schema.json과 같다(발행 전 백엔드 status_validate가 검사).

export interface StatusFile {
  schema_version: "0";
  halted: boolean;
  product_match_disabled: boolean;
  notice: string | null;
}

/** 빌드에 든 제한(빌드 중지 플래그, 제품 매칭 빌드 플래그). */
export interface BuildLimits {
  halted: boolean;
  product_match: boolean;
}

export interface Restrictions {
  halted: boolean; // true면 새 입력·결과 생성 차단
  product_match: boolean; // 제품 섹션을 보여도 되는가
  notice: string | null;
  stale: boolean; // 상태 파일을 읽지 못함 → STATUS_STALE_NOTICE 표시
}

/** NFR-9 표시 문구. */
export const STATUS_STALE_NOTICE = "최신 운영 상태를 확인하지 못함";

const KEYS = ["halted", "notice", "product_match_disabled", "schema_version"];

/** 스키마와 같은 런타임 검사. 형식이 틀리면 null(읽지 못한 것으로 처리, fail-closed). */
export function parseStatus(raw: unknown): StatusFile | null {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw))
    return null;
  const o = raw as Record<string, unknown>;
  const keys = Object.keys(o).sort();
  if (keys.length !== KEYS.length || keys.some((k, i) => k !== KEYS[i]))
    return null; // 켜기 키를 포함해 모르는 키가 있거나 빠짐
  const notice = o.notice;
  const noticeOk =
    notice === null ||
    (typeof notice === "string" &&
      notice.length >= 1 &&
      [...notice].length <= 200);
  if (
    o.schema_version !== "0" ||
    typeof o.halted !== "boolean" ||
    typeof o.product_match_disabled !== "boolean" ||
    !noticeOk
  )
    return null;
  return o as unknown as StatusFile;
}

/**
 * fetched: 이번 시작에서 읽은 상태 파일(읽지 못했거나 형식이 틀리면 null).
 * lastKnown: 기기에 남긴 마지막 확인 상태(없으면 null). 건강 입력과 섞지 않는다(NFR-12).
 * 읽지 못하면 마지막 확인 상태와 빌드 제한 중 더 엄격한 쪽으로 진행한다.
 */
export function applyStatus(
  build: BuildLimits,
  fetched: StatusFile | null,
  lastKnown: StatusFile | null,
): Restrictions {
  const src = fetched ?? lastKnown;
  return {
    halted: build.halted || (src?.halted ?? false),
    product_match:
      build.product_match && !(src?.product_match_disabled ?? false),
    notice: src?.notice ?? null,
    stale: fetched === null,
  };
}
