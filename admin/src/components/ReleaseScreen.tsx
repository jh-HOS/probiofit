"use client";

// 검수·배포 화면(D3, 부록 C.2·AR-S3): 승인 요청 → 검수 → PR 생성 안내 → 발행 이력.
// 대시보드는 초안 상태만 바꾼다. 승인은 PR 리뷰, 발행은 승인된 PR 머지 후 발행 잡이 한다.
import { useCallback, useEffect, useState } from "react";
import { request } from "../lib/api";
import {
  allowedTransitions,
  mergedPrsUrl,
  type PrPlan,
  prPlan,
  splitDrafts,
  TRANSITION_LABEL,
  transitionRequest,
} from "../lib/release";
import type { Row } from "../lib/resources";
import { cell, DataTable } from "./DataTable";
import { ReviewPanel } from "./ReviewPanel";

const COLS = [
  "id",
  "section",
  "entity_key",
  "action",
  "status",
  "author",
  "reviewer",
  "updated_at",
];
const EVENT_COLS = ["at", "kind", "from_status", "to_status", "actor", "note"];

const msg = (err: unknown) =>
  err instanceof Error ? err.message : String(err);

export function ReleaseScreen() {
  const [actor, setActor] = useState("");
  const [note, setNote] = useState("");
  const [drafts, setDrafts] = useState<Row[]>([]);
  const [selected, setSelected] = useState<Row | null>(null);
  const [picked, setPicked] = useState<Set<unknown>>(new Set());
  const [plan, setPlan] = useState<PrPlan | null>(null);
  const [events, setEvents] = useState<{ id: unknown; rows: Row[] } | null>(
    null,
  );
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setDrafts(await request<Row[]>("GET", "/drafts"));
    } catch (err) {
      setError(`초안을 불러오지 못했습니다 — ${msg(err)}`);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const { active, reviewed, closed } = splitDrafts(drafts);

  async function move(to: string) {
    if (!selected) return;
    setError(null);
    try {
      const req = transitionRequest(selected.id, to, actor, note);
      const saved = await request<Row>(req.method, req.path, req.body);
      setNotice(`초안 #${String(saved.id)} → ${String(saved.status)}`);
      setSelected(null);
      setNote("");
      await load();
    } catch (err) {
      setError(msg(err));
    }
  }

  function makePr() {
    setError(null);
    try {
      setPlan(prPlan(chosen));
    } catch (err) {
      setPlan(null);
      setError(msg(err));
    }
  }

  function toggle(id: unknown) {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setPicked(next);
    setPlan(null);
  }

  async function showHistory(d: Row) {
    try {
      const r = await request<{ events: Row[] }>(
        "GET",
        `/drafts/${String(d.id)}`,
      );
      setEvents({ id: d.id, rows: r.events });
    } catch (err) {
      setError(msg(err));
    }
  }

  const moves = selected ? allowedTransitions(selected, actor) : [];
  const chosen = reviewed.filter((d) => picked.has(d.id)); // 새로고침 뒤 남은 선택은 버린다

  return (
    <>
      <header>
        <h2>검수·배포</h2>
        <div className="buttons">
          <label>
            행위자{" "}
            <input value={actor} onChange={(e) => setActor(e.target.value)} />
          </label>
          <button type="button" onClick={load}>
            새로고침
          </button>
        </div>
      </header>
      {notice ? <p className="notice">{notice}</p> : null}
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}

      <ReviewPanel key={JSON.stringify(drafts)} drafts={drafts} />

      <h3>1. 승인 요청·검수</h3>
      <p className="muted small">
        작성자는 승인 요청, 작성자가 아닌 사람은 검수 완료·수정 요청을 합니다.
      </p>
      <DataTable
        columns={COLS}
        rows={active}
        selectedId={selected?.id}
        onSelect={(r) => {
          setSelected(r);
          setNotice(null);
        }}
      />
      {selected ? (
        <div className="buttons">
          <span>초안 #{String(selected.id)}</span>
          <input
            aria-label="메모"
            placeholder="메모(선택)"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          {moves.map((to) => (
            <button key={to} type="button" onClick={() => move(to)}>
              {TRANSITION_LABEL[to] ?? to}
            </button>
          ))}
          {moves.length === 0 ? (
            <span className="muted small">
              {actor.trim()
                ? "이 행위자가 할 수 있는 전이가 없습니다"
                : "행위자를 입력하세요"}
            </span>
          ) : null}
        </div>
      ) : null}

      <h3>2. PR 생성 안내</h3>
      <p className="muted small">
        검수 완료 초안을 골라 PR 링크를 만듭니다. 승인은 PR 리뷰로만 합니다.
        이미 PR로 옮긴 초안도 목록에 남으니 머지된 PR 목록과 대조하세요.
      </p>
      {reviewed.length === 0 ? (
        <p className="muted">검수 완료 초안이 없습니다.</p>
      ) : (
        <ul className="pick-list">
          {reviewed.map((d) => (
            <li key={String(d.id)}>
              <label>
                <input
                  type="checkbox"
                  checked={picked.has(d.id)}
                  onChange={() => toggle(d.id)}
                />{" "}
                #{String(d.id)} {cell(d.section)}:{cell(d.entity_key)} (
                {cell(d.action)}, 작성 {cell(d.author)}, 검수 {cell(d.reviewer)}
                )
              </label>
            </li>
          ))}
        </ul>
      )}
      <div className="buttons">
        <button type="button" disabled={chosen.length === 0} onClick={makePr}>
          PR 링크 생성
        </button>
      </div>
      {plan ? (
        <section className="detail">
          <p>
            <a href={plan.url} target="_blank" rel="noopener noreferrer">
              GitHub에서 PR 열기 ({plan.branch})
            </a>
          </p>
          <p className="small">
            브랜치를 먼저 올려야 PR 페이지가 열립니다. 순서:
          </p>
          <pre>{plan.commands.join("\n")}</pre>
          <p className="small">{plan.changesPath}</p>
          <pre>{plan.changes}</pre>
        </section>
      ) : null}

      <h3>3. 발행 이력</h3>
      <p className="muted small">
        끝난 초안(검수 완료·철회)과 감사 이력입니다. 실제 발행은{" "}
        <a href={mergedPrsUrl()} target="_blank" rel="noopener noreferrer">
          머지된 PR 목록
        </a>
        에서 확인합니다.
      </p>
      <DataTable
        columns={COLS}
        rows={closed}
        selectedId={events?.id}
        onSelect={showHistory}
      />
      {events ? (
        <>
          <h4>초안 #{String(events.id)} 감사 이력</h4>
          <DataTable
            columns={EVENT_COLS}
            rows={events.rows}
            selectedId={null}
            onSelect={() => {}}
          />
        </>
      ) : null}
    </>
  );
}
