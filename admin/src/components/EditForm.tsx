"use client";

// 공통 편집 폼(D1). 필드 정의만 받아 어느 테이블이든 같은 방식으로 편집한다.
import { type FormEvent, useState } from "react";
import {
  type Field,
  type FormValues,
  parseForm,
  toFormValues,
} from "../lib/form";

interface Props {
  title: string;
  fields: readonly Field[];
  initial?: Record<string, unknown> | null;
  onSubmit: (body: Record<string, unknown>) => Promise<void>;
  onCancel: () => void;
}

export function EditForm({
  title,
  fields,
  initial,
  onSubmit,
  onCancel,
}: Props) {
  const [values, setValues] = useState<FormValues>(() =>
    toFormValues(fields, initial),
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const parsed = parseForm(fields, values);
    if (!parsed.ok) {
      setErrors(parsed.errors);
      return;
    }
    setErrors({});
    setServerError(null);
    setBusy(true);
    try {
      await onSubmit(parsed.body);
    } catch (err) {
      setServerError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const set = (name: string, v: string) =>
    setValues((prev) => ({ ...prev, [name]: v }));

  return (
    <form className="edit-form" onSubmit={submit} noValidate>
      <h3>{title}</h3>
      {fields.map((f) => {
        const id = `f-${f.name}`;
        const value = values[f.name] ?? "";
        return (
          <div key={f.name} className="field">
            <label htmlFor={id}>
              {f.label}
              {f.required ? " *" : ""}
            </label>
            {f.kind === "select" ? (
              <select
                id={id}
                value={value}
                onChange={(e) => set(f.name, e.target.value)}
              >
                <option value="">선택</option>
                {f.options?.map((o) => (
                  <option key={o} value={o}>
                    {o}
                  </option>
                ))}
              </select>
            ) : f.kind === "json" || f.kind === "textarea" ? (
              <textarea
                id={id}
                rows={f.kind === "json" ? 8 : 3}
                spellCheck={false}
                value={value}
                onChange={(e) => set(f.name, e.target.value)}
              />
            ) : (
              <input
                id={id}
                type={f.kind === "number" ? "number" : "text"}
                value={value}
                onChange={(e) => set(f.name, e.target.value)}
              />
            )}
            {f.help ? <small>{f.help}</small> : null}
            {errors[f.name] ? <p className="error">{errors[f.name]}</p> : null}
          </div>
        );
      })}
      {serverError ? (
        <p className="error" role="alert">
          {serverError}
        </p>
      ) : null}
      <div className="buttons">
        <button type="submit" disabled={busy}>
          {busy ? "저장 중…" : "저장(초안)"}
        </button>
        <button type="button" onClick={onCancel}>
          취소
        </button>
      </div>
    </form>
  );
}
