"use client";

import { useEffect, useRef, useState } from "react";
import { SELECTION_PAGE } from "../generated/features";
import { useBack } from "./back-nav";
import { EXTERNAL_NOTICE } from "./evidence-card";
import { INFO_PAGES, type InfoPage } from "./info-pages";
import { KbGate } from "./kb-gate";
import { TabIcon } from "./tab-icons";

// 입력 흐름과 이용 안내 뷰(SESSION_PLAN G7). 안내는 "/" 안의 인앱 뷰라 추가 요청·청크가 없다
// (AC-1.3c, NFR-1, check-export 3). 안내를 여는 동안 입력 흐름은 숨기기만 하고 그대로 둔다:
// 진행 중인 입력은 이 탭의 메모리에만 남고 URL·storage를 쓰지 않는다(AC-1.2).
// 하단 탭(H3, §6.4 앱다운 이동): 홈(입력 흐름)과 안내 뷰를 화면 아래에 고정한다. 탭끼리는 쌓지 않아
// 안내 뷰에서 뒤로 가기는 언제나 홈으로 돌아온다. 세 채널이 같은 번들이라 웹에도 같은 탭이 보인다.

const PAGES = SELECTION_PAGE ? [...INFO_PAGES, SELECTION_PAGE] : INFO_PAGES;

export function SiteShell() {
  const [view, setView] = useState<InfoPage | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const opener = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (view) heading.current?.focus();
  }, [view]);
  const close = () => {
    setView(null);
    opener.current?.focus(); // 연 버튼으로 포커스를 돌려준다
  };
  useBack(view !== null, () => {
    close();
    return false;
  });

  return (
    <>
      <div hidden={view !== null} data-flow>
        <KbGate />
      </div>
      {view && (
        <article data-info={view.id} aria-labelledby="info-title">
          <h2 id="info-title" tabIndex={-1} ref={heading}>
            {view.title}
          </h2>
          <view.Body />
          <p>
            <button
              type="button"
              className="secondary"
              data-action="info-close"
              onClick={close}
            >
              돌아가기
            </button>
          </p>
        </article>
      )}
      <footer className="site-footer">
        <p className="muted">{EXTERNAL_NOTICE}</p>
      </footer>
      <nav className="tab-bar" aria-label="이용 안내">
        <button
          type="button"
          data-tab="home"
          aria-pressed={view === null}
          onClick={() => view && close()}
        >
          <TabIcon id="home" />홈
        </button>
        {PAGES.map((p) => (
          <button
            key={p.id}
            type="button"
            data-info-link={p.id}
            aria-pressed={view?.id === p.id}
            onClick={(e) => {
              opener.current = e.currentTarget;
              setView(p);
            }}
          >
            <TabIcon id={p.id} />
            {p.title}
          </button>
        ))}
      </nav>
    </>
  );
}
