"use client";

// 공통 테이블 화면(D1). 리소스 정의 하나로 목록·동작 버튼·공통 폼을 그린다(§11.2 축소 ①).
import { useCallback, useEffect, useState } from "react";
import { csvUrl, request } from "../lib/api";
import type { Action, Resource, Row } from "../lib/resources";
import { DataTable } from "./DataTable";
import { EditForm } from "./EditForm";

export function TableScreen({ res }: { res: Resource }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Row | null>(null);
  const [action, setAction] = useState<Action | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async (r: Resource) => {
    setLoadError(null);
    try {
      setRows(await request<Row[]>("GET", r.listPath));
    } catch (err) {
      setRows([]);
      setLoadError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    setSelected(null);
    setAction(null);
    setNotice(null);
    load(res);
  }, [res, load]);

  async function save(body: Record<string, unknown>) {
    if (!action) return;
    const saved = await request<Row>(
      action.method,
      action.path(selected),
      body,
    );
    setNotice(`${res.label} id=${String(saved.id)} 저장됨`);
    setAction(null);
    setSelected(null);
    await load(res);
  }

  return (
    <>
      <header>
        <h2>{res.label}</h2>
        <div className="buttons">
          <button type="button" onClick={() => load(res)}>
            새로고침
          </button>
          {res.actions.map((a) => (
            <button
              key={a.label}
              type="button"
              disabled={a.needsRow && !selected}
              onClick={() => {
                setNotice(null);
                setAction(a);
              }}
            >
              {a.label}
            </button>
          ))}
          {res.csv ? (
            <a className="button" href={csvUrl(res.csv)}>
              CSV 내보내기
            </a>
          ) : null}
        </div>
      </header>
      {notice ? <p className="notice">{notice}</p> : null}
      {loadError ? (
        <p className="error" role="alert">
          목록을 불러오지 못했습니다 — {loadError}
        </p>
      ) : null}
      {action ? (
        <EditForm
          key={`${res.key}:${action.label}:${String(selected?.id ?? "new")}`}
          title={`${action.label}${action.needsRow && selected ? ` — id=${String(selected.id)}` : ""}`}
          fields={action.fields}
          initial={action.needsRow ? selected : null}
          onSubmit={save}
          onCancel={() => setAction(null)}
        />
      ) : null}
      <DataTable
        columns={res.columns}
        rows={rows}
        selectedId={selected?.id}
        onSelect={(r) => {
          setSelected(r);
          setAction(null);
        }}
      />
    </>
  );
}
