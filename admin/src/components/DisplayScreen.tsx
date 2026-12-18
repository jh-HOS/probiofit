"use client";

import { useEffect, useState } from "react";
import defaults from "../../../kb/display-defaults.json";
import { request } from "../lib/api";
import type { Field } from "../lib/form";
import { EDITABLE_STATUSES, NOTE_FIELD } from "../lib/kb";
import type { Row } from "../lib/resources";
import { EditForm } from "./EditForm";

type Section = "display" | "warnings";
type Item = Row & { id: string; text: string };
type Catalog = Record<Section, Item[]>;
const fields = (row: Item, section: Section): Field[] => {
  const fields: Field[] = [{ name: "text", label: "문구", kind: "textarea" }];
  if ("order" in row)
    fields.push({
      name: "order",
      label: "같은 묶음 안 표시 순서",
      kind: "number",
      required: true,
    });
  if ("expanded" in row)
    fields.push({
      name: "mode",
      label: "카드 상세 기본 표시",
      kind: "select",
      options: ["펼침", "접힘"],
      required: true,
    });
  if (section === "warnings")
    fields.push({
      name: "citation",
      label: "경고 근거",
      kind: "json",
      required: true,
    });
  return [...fields, NOTE_FIELD];
};

export function DisplayScreen() {
  const [data, setData] = useState<Catalog>();
  const [drafts, setDrafts] = useState<Row[]>([]);
  const [author, setAuthor] = useState("");
  const [selected, select] = useState<{ section: Section; item: Item }>();
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([
      request<Catalog>("GET", "/review/display"),
      ...(["display", "warnings"] as const).map((s) =>
        request<Row[]>("GET", `/drafts?section=${s}`),
      ),
    ] as const)
      .then(([catalog, ...lists]) => {
        setDrafts(lists.flat());
        setData(catalog);
      })
      .catch((e) => setError(String(e)));
  }, []);
  const actor = author.trim();
  const draft = [...drafts]
    .reverse()
    .find(
      (d) =>
        d.author === actor &&
        d.section === selected?.section &&
        d.entity_key === selected?.item.id &&
        d.action === "upsert" &&
        EDITABLE_STATUSES.has(String(d.status)),
    );
  const defaultText = defaults.find(
    (row) => row.id === selected?.item.id,
  )?.text;
  const initial = draft
    ? ({
        ...selected?.item,
        text: defaultText,
        ...(draft.payload as Row),
      } as Item)
    : selected?.item;
  async function save(body: Row) {
    if (!selected || !initial) return;
    const { section, item } = selected;
    const { mode, note, ...values } = body;
    const payload: Row = {
      ...item,
      ...values,
      text: body.text ?? "",
      ...(mode ? { expanded: mode === "펼침" } : {}),
      ...(section === "warnings" ? { version: Number(item.version) + 1 } : {}),
    };
    if (
      section === "display" &&
      ("order" in item || "expanded" in item) &&
      payload.text === defaultText
    )
      delete payload.text;
    const saved = draft
      ? await request<Row>("PUT", `/drafts/${draft.id}/payload`, {
          actor,
          payload,
          note,
        })
      : await request<Row>("POST", "/drafts", {
          section,
          entity_key: item.id,
          action: "upsert",
          payload,
          author: actor,
          note,
        });
    setDrafts((previous) => [
      ...previous.filter((d) => d.id !== saved.id),
      saved,
    ]);
    select(undefined);
    setNotice(
      `초안 #${saved.id} 저장됨(${saved.status}). 검수·배포 화면에서 변경 비교와 골든 시나리오를 확인하세요.`,
    );
  }
  function choices(title: string, section: Section, rows: Item[]) {
    return (
      <section>
        <h3>{title}</h3>
        {rows.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => {
              select({ section, item });
              setNotice("");
            }}
          >
            {String(item.rule_id ?? item.id)} · {item.text}
          </button>
        ))}
      </section>
    );
  }
  return (
    <>
      <h2>입력·결과·안전</h2>
      {error && <p role="alert">{error}</p>}
      <label>
        작성자{" "}
        <input value={author} onChange={(e) => setAuthor(e.target.value)} />
      </label>
      {notice && <p className="notice">{notice}</p>}
      {data && (
        <>
          {choices(
            "입력 질문·선택지",
            "display",
            data.display.filter((r) => "order" in r),
          )}
          {choices(
            "결과 카드·빈 결과",
            "display",
            data.display.filter((r) => !("order" in r)),
          )}
          {choices("안전 경고·근거", "warnings", data.warnings)}
        </>
      )}
      {selected && initial && actor && (
        <EditForm
          key={JSON.stringify([
            selected.section,
            selected.item.id,
            actor,
            draft?.id,
          ])}
          title={`${String(initial.rule_id ?? initial.id)} 편집`}
          fields={fields(selected.item, selected.section)}
          initial={{ ...initial, mode: initial.expanded ? "펼침" : "접힘" }}
          onSubmit={save}
          onCancel={() => select(undefined)}
        />
      )}
    </>
  );
}
