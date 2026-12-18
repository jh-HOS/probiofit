"use client";

import { useState } from "react";
import { request } from "../lib/api";
import type { Row } from "../lib/resources";

interface Diff {
  base_kb_version: string;
  validation_errors: string[];
  changes: {
    draft_id: number;
    section: string;
    entity_key: string;
    kind: string;
    fields: { field: string; before: unknown; after: unknown }[];
  }[];
}
interface Preview {
  engine_version: string;
  base_digest: string;
  after_digest: string;
  results: { id: string; before: unknown; after: unknown; changed: boolean }[];
}
const json = (value: unknown) => JSON.stringify(value, null, 2);

export function ReviewPanel({ drafts }: { drafts: Row[] }) {
  const [ids, setIds] = useState<number[]>([]);
  const [diff, setDiff] = useState<Diff | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [scenario, setScenario] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toggle(id: number) {
    setIds(ids.includes(id) ? ids.filter((v) => v !== id) : [...ids, id]);
    setDiff(null);
    setPreview(null);
    setError(null);
  }
  async function run(kind: "diff" | "preview") {
    setBusy(true);
    setError(null);
    setPreview(null);
    setDiff(null);
    try {
      const body = { draft_ids: ids };
      const comparison = await request<Diff>("POST", "/review/diff", body);
      setDiff(comparison);
      if (kind === "preview" && comparison.validation_errors.length === 0) {
        setPreview(await request<Preview>("POST", "/review/preview", body));
        setScenario(0);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }
  const result = preview?.results[scenario];
  return (
    <section
      className="detail"
      aria-label="변경 비교·미리보기"
      data-review-panel
    >
      <h3>변경 전후 비교·시나리오 미리보기</h3>
      <p>
        기준 KB에 선택한 초안을 번호 순으로 적용합니다. 저장·발행하지 않습니다.
      </p>
      <fieldset disabled={busy}>
        <legend>비교할 초안 (최대 50개)</legend>
        {drafts
          .filter((d) => d.status !== "withdrawn")
          .map((d) => (
            <label key={String(d.id)} style={{ display: "block" }}>
              <input
                type="checkbox"
                checked={ids.includes(Number(d.id))}
                onChange={() => toggle(Number(d.id))}
              />
              #{String(d.id)} {String(d.section)}:{String(d.entity_key)} (
              {String(d.status)})
            </label>
          ))}
        {drafts.length === 0 ? <p>비교할 초안이 없습니다.</p> : null}
      </fieldset>
      <div className="buttons">
        <button
          type="button"
          disabled={busy || ids.length === 0 || ids.length > 50}
          onClick={() => run("diff")}
        >
          변경 비교
        </button>
        <button
          type="button"
          disabled={busy || ids.length === 0 || ids.length > 50}
          onClick={() => run("preview")}
        >
          골든 시나리오 실행
        </button>
      </div>
      {busy ? <p role="status">계산 중…</p> : null}
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      {diff ? (
        <div data-review-diff>
          <p>기준 KB 버전: {diff.base_kb_version}</p>
          {diff.validation_errors.length ? (
            <div role="alert" className="error">
              <p>변경 후 KB 검증 실패: 미리보기를 실행할 수 없습니다.</p>
              <pre>{diff.validation_errors.join("\n")}</pre>
            </div>
          ) : (
            <p>변경 후 KB 검증 통과</p>
          )}
          {diff.changes.map((change) => (
            <div key={change.draft_id}>
              <h4>
                #{change.draft_id} {change.section}:{change.entity_key} (
                {change.kind})
              </h4>
              {change.fields.length === 0 ? (
                <p>필드 변경 없음</p>
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>필드</th>
                      <th>변경 전</th>
                      <th>변경 후</th>
                    </tr>
                  </thead>
                  <tbody>
                    {change.fields.map((f) => (
                      <tr key={f.field}>
                        <th>{f.field}</th>
                        <td>
                          <pre>{json(f.before)}</pre>
                        </td>
                        <td>
                          <pre>{json(f.after)}</pre>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          ))}
        </div>
      ) : null}
      {preview ? (
        <div data-review-preview>
          <p>
            엔진 버전: {preview.engine_version} · 시나리오{" "}
            {preview.results.length}개
          </p>
          <details>
            <summary>계산에 사용한 KB 식별 해시</summary>
            <p>변경 전: {preview.base_digest}</p>
            <p>변경 후: {preview.after_digest}</p>
          </details>
          <label>
            시나리오{" "}
            <select
              value={scenario}
              onChange={(e) => setScenario(Number(e.target.value))}
            >
              {preview.results.map((r, i) => (
                <option key={r.id} value={i}>
                  {r.id} — {r.changed ? "결과 변경" : "결과 동일"}
                </option>
              ))}
            </select>
          </label>
          {result ? (
            <div>
              <p>{result.changed ? "결과 변경" : "결과 동일"}</p>
              <h4>변경 전 엔진 결과</h4>
              <pre data-result="before">{json(result.before)}</pre>
              <h4>변경 후 엔진 결과</h4>
              <pre data-result="after">{json(result.after)}</pre>
            </div>
          ) : (
            <p>시나리오가 없습니다.</p>
          )}
        </div>
      ) : null}
    </section>
  );
}
