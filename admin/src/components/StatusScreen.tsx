"use client";

// 채널·기능 플래그 화면(D7, 부록 C.2·C.3, NFR-9): status.json의 끄기 전용 항목 편집.
// 폼(또는 JSON 직접 편집) → 서버 검사(켜기 시도·스키마 위반 차단) → PR 링크. 파일은 쓰지 않는다.
// 제품 매칭 빌드 플래그 등 나머지 설정은 다음 빌드에 반영되므로 마지막 빌드 기록을 읽기만 한다.
import { useCallback, useEffect, useRef, useState } from "react";
import { request } from "../lib/api";
import { CHANNEL_LABEL } from "../lib/ops";
import {
  type CheckResult,
  changeText,
  FIELD_LABEL,
  formFromDraft,
  parseDraft,
  type StatusFileState,
  type StatusForm,
  type StatusPrPlan,
  statusPrPlan,
  toForm,
  toStatus,
} from "../lib/statusFile";

const msg = (err: unknown) =>
  err instanceof Error ? err.message : String(err);
const pretty = (f: StatusForm) => `${JSON.stringify(toStatus(f), null, 2)}\n`;
const flag = (v: boolean | null | undefined) =>
  v === true ? "ON" : v === false ? "OFF" : "—";

export function StatusScreen() {
  const [data, setData] = useState<StatusFileState | null>(null);
  const [form, setForm] = useState<StatusForm>(toForm(null));
  const [text, setText] = useState(pretty(toForm(null)));
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [plan, setPlan] = useState<StatusPrPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [custom, setCustom] = useState(false); // JSON을 폼과 다르게 직접 편집 중
  // 편집·새 요청마다 올린다. 늦게 온 응답은 번호가 다르면 버린다(오래된 검사 결과·덮어쓰기 방지).
  const seq = useRef(0);

  const reset = useCallback(() => {
    seq.current += 1;
    setCheck(null);
    setPlan(null);
    setError(null);
  }, []);

  const load = useCallback(async () => {
    reset();
    const my = seq.current;
    try {
      const s = await request<StatusFileState>("GET", "/status-file");
      setData(s); // 발행본·빌드 표는 늘 반영, 그 사이 편집했으면 폼만 덮어쓰지 않는다
      if (my !== seq.current) return;
      const f = toForm(s.current);
      setForm(f);
      setText(pretty(f));
      setCustom(false);
    } catch (err) {
      if (my === seq.current)
        setError(`상태 파일을 불러오지 못했습니다 — ${msg(err)}`);
    }
  }, [reset]);

  useEffect(() => {
    load();
  }, [load]);

  function edit(next: StatusForm) {
    setForm(next);
    setText(pretty(next));
    setCustom(false);
    reset();
  }

  function editText(t: string) {
    setText(t);
    reset();
    const p = parseDraft(t);
    const f = "value" in p ? formFromDraft(p.value) : null;
    if (f) setForm(f);
    setCustom(f === null || pretty(f) !== t);
  }

  async function runCheck() {
    reset();
    const my = seq.current;
    const parsed = parseDraft(text);
    if ("error" in parsed) {
      setError(parsed.error);
      return;
    }
    try {
      const r = await request<CheckResult>(
        "POST",
        "/status-file/check",
        parsed.value,
      );
      if (my !== seq.current) return;
      setCheck(r);
      if (r.changes.length > 0) setPlan(statusPrPlan(r, new Date()));
    } catch (err) {
      if (my === seq.current) setError(`차단 — ${msg(err)}`);
    }
  }

  return (
    <>
      <header>
        <h2>채널·기능 플래그</h2>
        <div className="buttons">
          <button type="button" onClick={load}>
            새로고침
          </button>
        </div>
      </header>
      <p className="muted small">
        빌드 없이 바뀌는 것은 <code>status.json</code>의 결과 중지·제품 매칭
        끄기·공지뿐이며 모두 끄기 전용입니다. 무엇을 켜는 항목은 없고, 해제는
        빌드 상태로 돌아갈 뿐입니다. 변경은 승인된 PR 머지로만 됩니다.
      </p>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      {data?.errors.length ? (
        <p className="error">
          발행본 {data.path} 검사 실패: {data.errors.join("; ")}
        </p>
      ) : null}

      <h3>1. 상태 파일 편집</h3>
      <fieldset>
        <legend>{data?.path ?? "web/public/status.json"}</legend>
        <label>
          <input
            type="checkbox"
            checked={form.halted}
            onChange={(e) => edit({ ...form, halted: e.target.checked })}
          />{" "}
          {FIELD_LABEL.halted} — 새 세션의 입력·결과 생성을 막고 안내만 표시
        </label>
        <label>
          <input
            type="checkbox"
            checked={form.product_match_disabled}
            onChange={(e) =>
              edit({ ...form, product_match_disabled: e.target.checked })
            }
          />{" "}
          {FIELD_LABEL.product_match_disabled} — 해제해도 빌드 플래그를 따를 뿐
          켜지 않음
        </label>
        <label>
          {FIELD_LABEL.notice}{" "}
          <input
            value={form.notice}
            maxLength={200}
            placeholder="비우면 null"
            onChange={(e) => edit({ ...form, notice: e.target.value })}
          />
        </label>
      </fieldset>
      <label className="small">
        제안할 내용(JSON 직접 편집 가능, 서버가 검사)
        <textarea
          rows={7}
          value={text}
          onChange={(e) => editText(e.target.value)}
        />
      </label>
      {custom ? (
        <p className="muted small">
          JSON 직접 편집 중: 폼이 아니라 이 내용을 검사합니다. 폼을 누르면 폼
          값으로 바뀝니다.
        </p>
      ) : null}
      <div className="buttons">
        <button type="button" onClick={runCheck}>
          검사
        </button>
      </div>

      {check ? (
        <section className="detail">
          {check.current_errors?.length ? (
            <p className="error">
              발행본이 깨져 있어 모든 항목이 바뀐 것으로 보입니다:{" "}
              {check.current_errors.join("; ")}
            </p>
          ) : null}
          {check.changes.length === 0 ? (
            <p>발행본과 같습니다. 바꿀 항목이 없습니다.</p>
          ) : (
            <ul>
              {check.changes.map((c) => (
                <li key={c.field}>{changeText(c)}</li>
              ))}
            </ul>
          )}
        </section>
      ) : null}
      {plan && check ? (
        <section className="detail">
          <h3>2. PR 생성 안내</h3>
          <p>
            <a href={plan.url} target="_blank" rel="noopener noreferrer">
              GitHub에서 PR 열기 ({plan.branch})
            </a>
          </p>
          <p className="small">브랜치를 먼저 올려야 PR 페이지가 열립니다.</p>
          <pre>{plan.commands.join("\n")}</pre>
          <p className="small">{check.path}</p>
          <pre>{check.content}</pre>
        </section>
      ) : null}

      <h3>다음 빌드에 반영되는 설정(읽기 전용)</h3>
      <table>
        <thead>
          <tr>
            <th>채널</th>
            <th>제품 매칭 빌드 플래그</th>
            <th>KB 버전</th>
            <th>빌드</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(data?.builds ?? {}).map(([ch, b]) => (
            <tr key={ch}>
              <td>{CHANNEL_LABEL[ch] ?? ch}</td>
              <td>{b?.error ?? flag(b?.feature_product_match)}</td>
              <td>{b?.kb_version ?? "—"}</td>
              <td>{b ? (b.mode ?? "—") : "빌드 기록 없음"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">
        제품 매칭·호환 앱 버전·문의 링크는 빌드 env(
        <code>FEATURE_PRODUCT_MATCH</code> 등)로 정하고 다음 빌드·배포에
        반영됩니다. 비밀 키는 대시보드에 두지 않습니다.
      </p>
    </>
  );
}
