"use client";

import {
  type Kb,
  type KbLoadError,
  loadKb,
  type Restrictions,
  STATUS_STALE_NOTICE,
} from "@probiofit/engine";
import { useEffect, useRef, useState } from "react";
import { KB_SHA256, KB_URL, KB_VERSION } from "../generated/kb-meta";
import { loadOperatingStatus } from "./operating-status";
import { StartFlow } from "./start-flow";

type LoadState =
  | { kind: "loading" }
  | { kind: "ready"; kb: Kb }
  | { kind: "error" }
  | { kind: "blocked"; reason: KbLoadError };

// KB를 다 받고 엔진 로더가 sha256·호환성을 확인하기 전에는 입력을 열지 않는다
// (NFR-1 선로딩, NFR-4 변조 차단, 부록 C.3).
const BLOCKED_TEXT: Record<KbLoadError, string> = {
  hash_mismatch: "데이터가 손상되었거나 변경되어 사용할 수 없습니다.",
  parse_error: "데이터를 읽을 수 없어 사용할 수 없습니다.",
  incompatible: "이 버전에서 읽을 수 없는 데이터라 사용할 수 없습니다.",
  crypto_unavailable: "보안 연결(https)에서만 사용할 수 있습니다.",
};

export function KbGate() {
  const [state, setState] = useState<LoadState>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [restrictions, setRestrictions] = useState<Restrictions | null>(null);
  const statusRequest = useRef<Promise<Restrictions> | null>(null);

  useEffect(() => {
    let cancelled = false;
    // 개발 모드에서 Effect가 다시 실행되어도 같은 시작 요청을 사용한다.
    statusRequest.current ??= loadOperatingStatus();
    void statusRequest.current.then((status) => {
      if (!cancelled) setRestrictions(status);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    // 첫 요청은 선로딩과 같은 기본 캐시 정책, 다시 시도는 캐시를 건너뛴다.
    fetch(KB_URL, attempt > 0 ? { cache: "reload" } : undefined)
      .then((res) => {
        if (!res.ok) throw new Error(`kb.json ${res.status}`);
        return res.arrayBuffer();
      })
      .then((bytes) => loadKb(bytes, KB_SHA256))
      .then((res) => {
        if (cancelled) return;
        setState(
          res.ok
            ? { kind: "ready", kb: res.kb }
            : { kind: "blocked", reason: res.error },
        );
      })
      .catch(() => {
        if (!cancelled) setState({ kind: "error" });
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  const kb =
    state.kind === "ready" && restrictions && !restrictions.halted
      ? state.kb
      : null;
  const errorText =
    state.kind === "error"
      ? "데이터를 불러오지 못했습니다. 네트워크 상태를 확인하고 다시 시도해 주세요."
      : state.kind === "blocked"
        ? BLOCKED_TEXT[state.reason]
        : null;

  return (
    <section aria-live="polite">
      {state.kind === "loading" && <p>데이터를 불러오는 중입니다.</p>}
      {state.kind === "ready" && !restrictions && (
        <p>운영 상태를 확인하는 중입니다.</p>
      )}
      {errorText && (
        <div data-kb-error>
          <p role="alert">{errorText}</p>
          <button
            type="button"
            data-action="kb-retry"
            onClick={() => {
              setState({ kind: "loading" });
              setAttempt((n) => n + 1);
            }}
          >
            다시 시도
          </button>
        </div>
      )}
      {restrictions?.stale && <p data-status-stale>{STATUS_STALE_NOTICE}</p>}
      {restrictions?.halted && (
        <p role="alert" data-status-halted>
          서비스 운영이 일시 중지되었습니다.
        </p>
      )}
      {restrictions?.notice && <p data-status-notice>{restrictions.notice}</p>}
      <StartFlow kb={kb} productMatch={restrictions?.product_match ?? false} />
      <p className="muted">
        KB {KB_VERSION} · {KB_SHA256.slice(0, 8)}
      </p>
    </section>
  );
}
