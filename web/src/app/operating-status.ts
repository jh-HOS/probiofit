import { applyStatus, parseStatus, type StatusFile } from "@probiofit/engine";
import { PRODUCT_MATCH, STATUS_URL } from "../generated/kb-meta";

// 기기에 남기는 유일한 값(NFR-12): 마지막으로 확인한 운영 제한. 건강 입력과 섞지 않도록 키는 이것 하나,
// 값은 parseStatus를 통과한 상태 파일 네 키뿐이다.
export const STATUS_KEY = "probiofit:operating-status";
const BUILD_LIMITS = {
  halted: false,
  product_match: PRODUCT_MATCH,
};

/** 네이티브 앱(Capacitor WebView)인가. 앱 번들의 /status.json은 빌드 시점 사본이라 쓰지 않는다(H4). */
function isNativeApp() {
  const cap = (
    globalThis as { Capacitor?: { isNativePlatform?: () => boolean } }
  ).Capacitor;
  if (cap?.isNativePlatform?.() === true) return true;
  // Capacitor 기본 출처: iOS capacitor://localhost, Android https://localhost
  const { protocol, hostname } = globalThis.location ?? {};
  return (
    hostname === "localhost" &&
    (protocol === "capacitor:" || protocol === "https:")
  );
}

/** 이번 시작에서 읽을 상태 파일 URL. 앱인데 호스팅 URL이 없으면 null(조회 실패로 처리, fail-closed). */
function statusSource(): string | null {
  if (!isNativeApp()) return "/status.json";
  return STATUS_URL;
}

async function fetchStatus(url: string | null): Promise<StatusFile | null> {
  if (url === null) return null;
  try {
    const response = await fetch(url, {
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
      referrerPolicy: "no-referrer",
      signal: AbortSignal.timeout(5000),
    });
    if (response.ok) return parseStatus(await response.json());
  } catch {
    // 연결 실패와 잘못된 응답은 마지막 확인 상태로 처리한다.
  }
  return null;
}

export async function loadOperatingStatus() {
  const fetched = await fetchStatus(statusSource());

  let lastKnown: StatusFile | null = null;
  try {
    const saved = localStorage.getItem(STATUS_KEY);
    if (fetched) {
      // 운영 제한과 공지만 저장한다. 정상 상태는 저장할 제한이 없다는 뜻이다.
      if (fetched.halted || fetched.product_match_disabled || fetched.notice) {
        localStorage.setItem(STATUS_KEY, JSON.stringify(fetched));
      } else if (saved !== null) {
        localStorage.removeItem(STATUS_KEY);
      }
    } else if (saved !== null) {
      lastKnown = parseStatus(JSON.parse(saved));
      // 손상된 값은 지운다(내용을 믿을 수 없어 빌드 제한만 남음). 이 앱만 쓰는 키라 손상은 기기
      // 조작뿐이고, 그 사용자는 저장소를 지워도 같은 결과라 중지로 고정하지 않는다.
      if (lastKnown === null) localStorage.removeItem(STATUS_KEY);
    }
  } catch {
    // 저장소 사용이 제한되거나 값이 손상되어도 이번 조회와 빌드 제한을 적용한다.
  }
  return applyStatus(BUILD_LIMITS, fetched, lastKnown);
}
