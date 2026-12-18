"use client";

// 지식베이스 화면(D2, 부록 C.2): 균주 검색 → 현재 값·초안 검수 상태·이력 조회 → 공통 폼으로 초안 저장.
import { useCallback, useEffect, useState } from "react";
import { request } from "../lib/api";
import {
  changedFields,
  editTarget,
  NOTE_FIELD,
  STRAIN_FIELDS,
  type StrainDetail,
  saveRequest,
} from "../lib/kb";
import type { Row } from "../lib/resources";
import { cell, DataTable } from "./DataTable";
import { EditForm } from "./EditForm";

const LIST_COLS = [
  "id",
  "display_name",
  "genus",
  "species",
  "strain_designation",
  "kb_status",
];
const DRAFT_COLS = [
  "id",
  "status",
  "author",
  "reviewer",
  "changed",
  "updated_at",
];
const EVENT_COLS = ["at", "kind", "from_status", "to_status", "actor", "note"];

const msg = (err: unknown) =>
  err instanceof Error ? err.message : String(err);

export function KbScreen() {
  const [author, setAuthor] = useState("");
  const [q, setQ] = useState("");
  const [strains, setStrains] = useState<Row[]>([]);
  const [detail, setDetail] = useState<(StrainDetail & { id: string }) | null>(
    null,
  );
  const [events, setEvents] = useState<{ id: unknown; rows: Row[] } | null>(
    null,
  );
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const search = useCallback(async (text: string) => {
    setError(null);
    try {
      setStrains(
        await request<Row[]>("GET", `/strains?q=${encodeURIComponent(text)}`),
      );
    } catch (err) {
      setError(msg(err));
    }
  }, []);

  useEffect(() => {
    search("");
  }, [search]);

  async function open(id: string) {
    setEditing(false);
    setEvents(null);
    setError(null);
    try {
      const d = await request<StrainDetail>(
        "GET",
        `/strains/${encodeURIComponent(id)}`,
      );
      setDetail({ ...d, id });
    } catch (err) {
      setError(msg(err));
    }
  }

  async function showHistory(draft: Row) {
    try {
      const d = await request<{ events: Row[] }>(
        "GET",
        `/drafts/${String(draft.id)}`,
      );
      setEvents({ id: draft.id, rows: d.events });
    } catch (err) {
      setError(msg(err));
    }
  }

  const target = detail ? editTarget(detail, author.trim()) : null;

  async function save(body: Row) {
    if (!detail || !target) return;
    const req = saveRequest(detail.id, target.draftId, author.trim(), body);
    const saved = await request<Row>(req.method, req.path, req.body);
    setNotice(
      `초안 #${String(saved.id)} 저장됨(${String(saved.status)}). 검수 요청은 초안 화면에서 합니다.`,
    );
    await open(detail.id);
  }

  const draftRows = (detail?.drafts ?? []).map((d) => ({
    ...d,
    changed: changedFields(
      detail?.strain ?? null,
      (d.payload as Row) ?? {},
    ).join(", "),
  }));

  return (
    <>
      <header>
        <h2>지식베이스 · 균주</h2>
        <form
          className="buttons"
          onSubmit={(e) => {
            e.preventDefault();
            search(q);
          }}
        >
          <input
            aria-label="검색어"
            placeholder="id·학명·균주 표기·기탁 번호"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <button type="submit">검색</button>
        </form>
      </header>
      {notice ? <p className="notice">{notice}</p> : null}
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      <DataTable
        columns={LIST_COLS}
        rows={strains}
        selectedId={detail?.id}
        onSelect={(r) => open(String(r.id))}
      />
      {detail ? (
        <section className="detail">
          <h3>{cell(detail.strain?.display_name ?? detail.id)}</h3>
          <dl>
            {STRAIN_FIELDS.map((f) => (
              <div key={f.name}>
                <dt>{f.label}</dt>
                <dd>{cell(detail.strain?.[f.name]) || "—"}</dd>
              </div>
            ))}
          </dl>
          <div className="buttons">
            <label>
              작성자{" "}
              <input
                value={author}
                onChange={(e) => setAuthor(e.target.value)}
              />
            </label>
            <button
              type="button"
              disabled={!author.trim()}
              onClick={() => setEditing(true)}
            >
              {target?.draftId
                ? `초안 #${target.draftId} 이어서 수정`
                : "편집(새 초안)"}
            </button>
          </div>
          {editing && target ? (
            <EditForm
              key={`${detail.id}:${target.draftId ?? "new"}:${author}`}
              title={`${detail.id} 편집 → 초안 저장`}
              fields={[...STRAIN_FIELDS, NOTE_FIELD]}
              initial={target.initial}
              onSubmit={save}
              onCancel={() => setEditing(false)}
            />
          ) : null}
          <h4>초안·검수 상태</h4>
          <DataTable
            columns={DRAFT_COLS}
            rows={draftRows}
            selectedId={events?.id}
            onSelect={showHistory}
          />
          {events ? (
            <>
              <h4>초안 #{String(events.id)} 변경 이력</h4>
              <DataTable
                columns={EVENT_COLS}
                rows={events.rows}
                selectedId={null}
                onSelect={() => {}}
              />
            </>
          ) : null}
        </section>
      ) : null}
    </>
  );
}
