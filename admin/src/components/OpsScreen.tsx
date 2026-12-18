"use client";

// 운영 현황 화면(D5, 부록 C.2·C.3): 세 채널의 공개 버전(git 태그)·빌드 기록·스토어 심사 상태,
// 마지막 성공 수집 시각. 배포 동작은 없다. 스토어 심사 상태만 수동으로 기록한다(append-only).
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { request } from "../lib/api";
import {
  buildSummary,
  CHANNEL_LABEL,
  consistencyText,
  type OpsStatus,
  publicVersion,
  STORE_LABEL,
  STORE_STATUS,
  short,
  storeRequest,
  storeSummary,
} from "../lib/ops";

const msg = (err: unknown) =>
  err instanceof Error ? err.message : String(err);

const EMPTY = { app_version: "", status: "", actor: "", note: "" };

export function OpsScreen() {
  const [data, setData] = useState<OpsStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [channel, setChannel] = useState("ios");
  const [form, setForm] = useState(EMPTY);

  const load = useCallback(async () => {
    setError(null);
    try {
      setData(await request<OpsStatus>("GET", "/ops/status"));
    } catch (err) {
      setError(`운영 현황을 불러오지 못했습니다 — ${msg(err)}`);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setNotice(null);
    const r = storeRequest(form);
    if ("error" in r) {
      setError(r.error);
      return;
    }
    try {
      await request("POST", `/ops/store/${channel}`, r.body);
      setNotice(`${CHANNEL_LABEL[channel]} 스토어 상태 기록됨`);
      setForm(EMPTY);
      await load();
    } catch (err) {
      setError(`기록 실패 — ${msg(err)}`);
    }
  }

  const set = (k: keyof typeof EMPTY) => (v: string) =>
    setForm((f) => ({ ...f, [k]: v }));

  return (
    <>
      <header>
        <h2>운영 현황</h2>
        <div className="buttons">
          <button type="button" onClick={load}>
            새로고침
          </button>
        </div>
      </header>
      <p className="muted small">
        공개 버전은 배포한 커밋에 단 annotated 태그(<code>git tag -a</code>){" "}
        <code>deploy/&lt;채널&gt;/v&lt;KB 버전&gt;</code> 중 가장 최근 것, 빌드
        기록은 마지막 <code>build-channels</code> 산출물의 manifest입니다.
      </p>
      {notice ? <p className="notice">{notice}</p> : null}
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      {data ? (
        <>
          <div className="table-wrap">
            <table>
              <caption className="small">채널별 버전</caption>
              <thead>
                <tr>
                  <th scope="col">채널</th>
                  <th scope="col">공개 버전</th>
                  <th scope="col">태그 커밋·시각</th>
                  <th scope="col">빌드 기록</th>
                  <th scope="col">스토어 심사</th>
                  <th scope="col">확인</th>
                </tr>
              </thead>
              <tbody>
                {data.channels.map((c) => (
                  <tr key={c.channel}>
                    <th scope="row">{CHANNEL_LABEL[c.channel] ?? c.channel}</th>
                    <td>{publicVersion(c)}</td>
                    <td>
                      {c.public
                        ? `${short(c.public.commit)} · ${c.public.tagged_at}`
                        : "—"}
                    </td>
                    <td>{buildSummary(c.build)}</td>
                    <td>
                      {storeSummary(c)}
                      {c.store?.note ? <small> — {c.store.note}</small> : null}
                    </td>
                    <td title={c.checks.join("\n")}>
                      {c.checks.length ? c.checks.join(" / ") : "이상 없음"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>{consistencyText(data.bundles_consistent)}</p>
          {data.warnings.map((w) => (
            <p key={w} className="error">
              {w}
            </p>
          ))}

          <h3>마지막 성공 수집</h3>
          {data.ingests.length === 0 ? (
            <p className="muted">수집 실행 기록이 없습니다.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">원천</th>
                    <th scope="col">마지막 성공 시각</th>
                    <th scope="col">마지막 실행 상태</th>
                    <th scope="col">마지막 실행 시작</th>
                  </tr>
                </thead>
                <tbody>
                  {data.ingests.map((i) => (
                    <tr key={i.source_id}>
                      <th scope="row">{i.source_id}</th>
                      <td>{i.last_success_at ?? "성공 기록 없음"}</td>
                      <td>{i.last_status}</td>
                      <td>{i.last_started_at}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}

      <form className="edit-form" onSubmit={submit}>
        <h3>스토어 심사 상태 기록(수동)</h3>
        <label className="field">
          채널
          <select value={channel} onChange={(e) => setChannel(e.target.value)}>
            <option value="ios">iOS</option>
            <option value="android">Android</option>
          </select>
        </label>
        <label className="field">
          앱 버전(X.Y.Z)
          <input
            value={form.app_version}
            onChange={(e) => set("app_version")(e.target.value)}
          />
        </label>
        <label className="field">
          심사 상태
          <select
            value={form.status}
            onChange={(e) => set("status")(e.target.value)}
          >
            <option value="">선택</option>
            {STORE_STATUS.map((s) => (
              <option key={s} value={s}>
                {STORE_LABEL[s]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          행위자
          <input
            value={form.actor}
            onChange={(e) => set("actor")(e.target.value)}
          />
        </label>
        <label className="field">
          메모
          <textarea
            value={form.note}
            onChange={(e) => set("note")(e.target.value)}
          />
        </label>
        <div className="buttons">
          <button type="submit">기록</button>
        </div>
      </form>
    </>
  );
}
