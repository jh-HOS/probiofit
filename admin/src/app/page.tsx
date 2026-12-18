"use client";

// 대시보드 골격(D1, 부록 C.2). 왼쪽에서 화면을 고른다. 운영 현황(D5)·지식베이스(D2)·검수·배포(D3)·
// 채널·기능 플래그(D7)는 전용 화면,
// 나머지는 공통 테이블 화면.
// 저장은 초안·검수 상태까지만이다. 승인은 git PR 리뷰, 발행은 승인된 PR 머지로만 된다.
import { useState } from "react";
import { DisplayScreen } from "../components/DisplayScreen";
import { KbScreen } from "../components/KbScreen";
import { OpsScreen } from "../components/OpsScreen";
import { ProductScreen } from "../components/ProductScreen";
import { ReleaseScreen } from "../components/ReleaseScreen";
import { StatusScreen } from "../components/StatusScreen";
import { TableScreen } from "../components/TableScreen";
import { RESOURCES } from "../lib/resources";

const SCREENS = [
  { key: "ops", label: "운영 현황" },
  { key: "kb", label: "지식베이스" },
  { key: "display", label: "입력·결과·안전" },
  { key: "release", label: "검수·배포" },
  { key: "status", label: "채널·기능 플래그" },
  { key: "products", label: "제품 데이터" },
  ...RESOURCES,
];

export default function AdminPage() {
  const [view, setView] = useState("ops");
  const res = RESOURCES.find((r) => r.key === view);
  return (
    <div className="shell">
      <nav aria-label="화면">
        <h1>ProBio Fit 관리</h1>
        <ul>
          {SCREENS.map((s) => (
            <li key={s.key}>
              <button
                type="button"
                className="nav-item"
                aria-current={s.key === view ? "page" : undefined}
                onClick={() => setView(s.key)}
              >
                {s.label}
              </button>
            </li>
          ))}
        </ul>
        <p className="muted small">
          초안 저장만 합니다. 승인·발행은 git PR로 합니다.
        </p>
      </nav>
      <main>
        {res ? (
          <TableScreen res={res} />
        ) : view === "display" ? (
          <DisplayScreen />
        ) : view === "release" ? (
          <ReleaseScreen />
        ) : view === "ops" ? (
          <OpsScreen />
        ) : view === "status" ? (
          <StatusScreen />
        ) : view === "products" ? (
          <ProductScreen />
        ) : (
          <KbScreen />
        )}
      </main>
    </div>
  );
}
