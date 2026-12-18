"use client";

import { type FormEvent, useEffect, useState } from "react";
import { request } from "../lib/api";
import { CHANNEL_LABEL } from "../lib/ops";
import type { StatusFileState } from "../lib/statusFile";

interface Product {
  report_no: string;
  name: string;
  company: string | null;
  displayable: boolean;
  reasons: string[];
  badge: string | null;
  displayable_link_ids: number[];
  links: {
    id: number;
    strain_id: string;
    match_level: string;
    status: string;
    source: string;
    matched_source_string: string | null;
    manual_source_url: string | null;
    reviewer: string | null;
  }[];
}

export function ProductScreen() {
  const [products, setProducts] = useState<Product[] | null>(null);
  const [status, setStatus] = useState<StatusFileState | null>(null);
  const [productError, setProductError] = useState("");
  const [statusError, setStatusError] = useState("");
  const [search, setSearch] = useState(() => new URLSearchParams());

  useEffect(() => {
    let active = true;
    request<Product[]>("GET", `/products?${search}`).then(
      (rows) => {
        if (active) setProducts(rows);
      },
      (error: Error) => {
        if (active) setProductError(error.message);
      },
    );
    return () => {
      active = false;
    };
  }, [search]);

  useEffect(() => {
    let active = true;
    request<StatusFileState>("GET", "/status-file").then(
      (data) => {
        if (active) setStatus(data);
      },
      (error: Error) => {
        if (active) setStatusError(error.message);
      },
    );
    return () => {
      active = false;
    };
  }, []);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const next = new URLSearchParams();
    const query = String(data.get("q") ?? "").trim();
    const displayable = String(data.get("displayable") ?? "");
    if (query) next.set("q", query);
    if (displayable) next.set("displayable", displayable);
    setProducts(null);
    setProductError("");
    setSearch(next);
  }

  return (
    <section>
      <h2>제품 데이터</h2>
      <h3>제품 매칭 상태</h3>
      <p>다음 표시는 최근 빌드 기록을 기준으로 합니다.</p>
      {statusError ? <p role="alert">{statusError}</p> : null}
      {status ? (
        <>
          <p>
            운영 제한{" "}
            {status.errors.length || !status.current
              ? "확인 불가"
              : status.current.halted === true ||
                  status.current.product_match_disabled === true
                ? "적용 중"
                : "없음"}
          </p>
          <ul>
            {Object.entries(status.builds).map(([channel, build]) => (
              <li key={channel}>
                {CHANNEL_LABEL[channel] ?? channel}{" "}
                {build?.error ||
                typeof build?.feature_product_match !== "boolean"
                  ? "빌드 플래그 미확인"
                  : `${build.feature_product_match ? "ON" : "OFF"} (${build.mode ?? "빌드 유형 미확인"})`}
              </li>
            ))}
          </ul>
        </>
      ) : statusError ? null : (
        <p>플래그 확인 중</p>
      )}

      <form onSubmit={submit}>
        <label>
          신고번호·제품명·업체명 <input name="q" maxLength={100} />
        </label>{" "}
        <label>
          라벨 근거 기준{" "}
          <select name="displayable">
            <option value="">전체</option>
            <option value="true">표시 가능</option>
            <option value="false">표시 요건 미충족</option>
          </select>
        </label>{" "}
        <button type="submit">검색</button>
      </form>
      <p>
        최대 50건을 표시합니다. 연결 검수는 제품-균주 후보 화면에서 진행합니다.
      </p>
      {productError ? <p role="alert">{productError}</p> : null}
      {products === null && !productError ? <p>제품 조회 중</p> : null}
      {products?.length === 0 ? <p>조회된 제품 없음</p> : null}
      {products?.map((product) => (
        <details key={product.report_no}>
          <summary>
            {product.name} ({product.report_no}) ·{" "}
            {product.company || "업체 미확인"} ·{" "}
            {product.displayable ? "라벨 근거 충족" : "표시 요건 미충족"}
          </summary>
          {product.badge ? <p>{product.badge}</p> : null}
          {product.reasons.map((reason) => (
            <p key={reason}>{reason}</p>
          ))}
          {product.links.length > 0 ? (
            <table>
              <caption>균주 연결과 라벨 근거</caption>
              <thead>
                <tr>
                  <th>균주</th>
                  <th>수준</th>
                  <th>검수 상태</th>
                  <th>근거</th>
                  <th>표시 요건</th>
                </tr>
              </thead>
              <tbody>
                {product.links.map((link) => (
                  <tr key={link.id}>
                    <td>{link.strain_id}</td>
                    <td>{link.match_level}</td>
                    <td>
                      {link.status}
                      {link.reviewer ? ` (${link.reviewer})` : ""}
                    </td>
                    <td>
                      {link.source}
                      {link.matched_source_string
                        ? ` · ${link.matched_source_string}`
                        : ""}
                      {link.manual_source_url
                        ? ` · ${link.manual_source_url}`
                        : ""}
                    </td>
                    <td>
                      {product.displayable_link_ids.includes(link.id)
                        ? "충족"
                        : "미충족"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
        </details>
      ))}
    </section>
  );
}
