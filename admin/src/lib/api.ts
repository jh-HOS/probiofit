// 내부 API 호출(D1). 대시보드는 FastAPI가 /admin에서 같은 출처로 서빙하므로 상대 경로를 쓴다.
// 다른 출처(next dev 등)에서 붙일 때만 NEXT_PUBLIC_API_BASE를 준다(백엔드는 CORS를 열지 않음).

const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

/** FastAPI 오류 본문(detail 문자열 또는 검증 오류 배열)을 한 줄로 만든다. */
export function errorMessage(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return `${status}: ${detail}`;
  if (Array.isArray(detail)) {
    const parts = detail.map((d: { loc?: unknown[]; msg?: string }) =>
      [d.loc?.slice(1).join("."), d.msg].filter(Boolean).join(" "),
    );
    return `${status}: ${parts.join("; ")}`;
  }
  return `${status}: 요청 실패`;
}

export async function request<T>(
  method: string,
  path: string,
  body?: unknown,
): Promise<T> {
  const res = await fetch(BASE + path, {
    method,
    headers:
      body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) throw new Error(errorMessage(res.status, data));
  return data as T;
}

export const csvUrl = (table: string) => `${BASE}/csv/${table}`;
