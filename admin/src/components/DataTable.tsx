"use client";

// 공통 목록 표(D1). 열 이름 그대로 보여 주고, 객체·배열 값은 JSON으로 줄여 표시한다.
import type { Row } from "../lib/resources";

export function cell(v: unknown): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

interface Props {
  columns: readonly string[];
  rows: readonly Row[];
  selectedId: unknown;
  onSelect: (row: Row) => void;
}

export function DataTable({ columns, rows, selectedId, onSelect }: Props) {
  if (rows.length === 0) return <p className="muted">행이 없습니다.</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr
              key={String(r.id)}
              className={r.id === selectedId ? "selected" : undefined}
              onClick={() => onSelect(r)}
            >
              {columns.map((c) => (
                <td key={c} title={cell(r[c])}>
                  {cell(r[c])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
