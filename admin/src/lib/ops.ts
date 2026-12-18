// 운영 현황(D5, 부록 C.2): GET /ops/status 응답 타입과 표시용 순수 함수.
// 채널 공개 버전 = annotated git 태그 deploy/<채널>/v<KB 버전>, 빌드 기록 = dist/channels/<채널>/build-manifest.json,
// 스토어 심사 상태 = 수동 입력(POST /ops/store/{ios|android}). 배포 동작은 없다.

export const CHANNEL_LABEL: Record<string, string> = {
  web: "웹",
  ios: "iOS",
  android: "Android",
};

export const STORE_STATUS = [
  "not_submitted",
  "in_review",
  "approved",
  "rejected",
  "released",
] as const;
export type StoreStatus = (typeof STORE_STATUS)[number];

export const STORE_LABEL: Record<StoreStatus, string> = {
  not_submitted: "미제출",
  in_review: "심사 중",
  approved: "승인(미공개)",
  rejected: "거절",
  released: "스토어 공개",
};

export interface PublicTag {
  tag: string;
  version: string;
  commit: string;
  tagged_at: string;
}
export interface BuildRecord {
  kb_version?: string;
  kb_sha256?: string;
  bundle_sha256?: string;
  feature_product_match?: boolean;
  source_commit?: string | null;
  mode?: "release" | "dev";
  error?: string;
}
export interface StoreRecord {
  app_version: string;
  status: StoreStatus;
  actor: string;
  note: string | null;
  at: string;
}
export interface ChannelStatus {
  channel: string;
  public: PublicTag | null;
  build: BuildRecord | null;
  store: StoreRecord | null;
  checks: string[];
}
export interface Ingest {
  source_id: string;
  last_success_at: string | null;
  last_status: string;
  last_started_at: string;
}
export interface OpsStatus {
  channels: ChannelStatus[];
  bundles_consistent: boolean | null;
  ingests: Ingest[];
  warnings: string[];
}

export const short = (sha?: string | null) => (sha ? sha.slice(0, 12) : "—");

/** 화면 첫 줄: 채널의 현재 공개 버전. 태그가 없으면 "미배포". */
export function publicVersion(c: ChannelStatus): string {
  return c.public ? `v${c.public.version}` : "미배포";
}

/** 빌드 기록 한 줄. */
export function buildSummary(b: BuildRecord | null): string {
  if (!b) return "빌드 기록 없음";
  if (b.error) return b.error;
  const flag = b.feature_product_match ? "제품 ON" : "제품 OFF";
  return `KB ${b.kb_version} · ${b.mode === "dev" ? "dev" : `커밋 ${short(b.source_commit)}`} · ${flag}`;
}

export function storeSummary(c: ChannelStatus): string {
  if (c.channel === "web") return "해당 없음(공개 URL)";
  if (!c.store) return "기록 없음";
  return `${STORE_LABEL[c.store.status]} · 앱 ${c.store.app_version}`;
}

export function consistencyText(v: boolean | null): string {
  if (v === null) return "세 채널 빌드 중 없는 채널이 있어 비교하지 못함";
  return v
    ? "세 채널 빌드의 KB·번들 해시 일치"
    : "세 채널 빌드의 KB·번들 해시 불일치";
}

const SEMVER = /^\d+\.\d+\.\d+$/;

/** 스토어 상태 입력 검증. 오류 메시지 또는 요청 본문. */
export function storeRequest(input: {
  app_version: string;
  status: string;
  actor: string;
  note: string;
}): { error: string } | { body: Record<string, string> } {
  const v = input.app_version.trim();
  const actor = input.actor.trim();
  if (!SEMVER.test(v)) return { error: "앱 버전은 X.Y.Z 형식입니다" };
  if (!STORE_STATUS.includes(input.status as StoreStatus))
    return { error: "심사 상태를 고르세요" };
  if (!actor || actor.length > 64) return { error: "행위자는 1~64자입니다" };
  if (input.note.trim().length > 2000)
    return { error: "메모는 2000자 이하입니다" };
  const body: Record<string, string> = {
    app_version: v,
    status: input.status,
    actor,
  };
  if (input.note.trim()) body.note = input.note.trim();
  return { body };
}
