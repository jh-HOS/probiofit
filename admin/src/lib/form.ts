// 공통 편집 폼의 순수 로직(D1). 화면은 문자열 값만 다루고, 요청 본문 변환·검증은 여기서 한다.
// 축소 시(PRD §11.2 ①) 모든 화면이 이 폼 하나를 재사용하므로 필드 종류를 늘릴 때만 이 파일을 고친다.

export type FieldKind =
  | "text"
  | "textarea"
  | "select"
  | "json"
  | "number"
  | "list";

export interface Field {
  name: string;
  label: string;
  kind: FieldKind;
  required?: boolean;
  options?: readonly string[]; // select 전용
  help?: string;
}

export type FormValues = Record<string, string>;
export type ParseResult =
  | { ok: true; body: Record<string, unknown> }
  | { ok: false; errors: Record<string, string> };

/** 행(또는 빈 값)에서 폼 초기값을 만든다. 객체는 들여쓴 JSON 문자열로 보여 준다. */
export function toFormValues(
  fields: readonly Field[],
  row?: Record<string, unknown> | null,
) {
  const values: FormValues = {};
  for (const f of fields) {
    const v = row?.[f.name];
    if (v === null || v === undefined) values[f.name] = "";
    else if (f.kind === "json") values[f.name] = JSON.stringify(v, null, 2);
    else if (f.kind === "list" && Array.isArray(v))
      values[f.name] = v.join(", ");
    else values[f.name] = String(v);
  }
  return values;
}

/** 폼 값을 요청 본문으로 바꾼다. 빈 선택 필드는 본문에서 뺀다(서버 기본값 사용). */
export function parseForm(
  fields: readonly Field[],
  values: FormValues,
): ParseResult {
  const body: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  for (const f of fields) {
    const raw = (values[f.name] ?? "").trim();
    if (raw === "") {
      if (f.required) errors[f.name] = "필수 항목입니다";
      else if (f.kind === "list") body[f.name] = []; // 빈 목록은 "없음"으로 명시
      continue;
    }
    if (f.kind === "select" && f.options && !f.options.includes(raw)) {
      errors[f.name] = `허용 값: ${f.options.join(", ")}`;
    } else if (f.kind === "list") {
      body[f.name] = raw
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
    } else if (f.kind === "number") {
      const n = Number(raw);
      if (Number.isFinite(n)) body[f.name] = n;
      else errors[f.name] = "숫자가 아닙니다";
    } else if (f.kind === "json") {
      try {
        const parsed: unknown = JSON.parse(raw);
        if (
          typeof parsed === "object" &&
          parsed !== null &&
          !Array.isArray(parsed)
        ) {
          body[f.name] = parsed;
        } else errors[f.name] = "JSON 객체({ … })여야 합니다";
      } catch {
        errors[f.name] = "JSON 형식 오류";
      }
    } else body[f.name] = raw;
  }
  return Object.keys(errors).length > 0
    ? { ok: false, errors }
    : { ok: true, body };
}
