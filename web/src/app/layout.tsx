import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { preload } from "react-dom";
import { KB_URL } from "../generated/kb-meta";
import "./globals.css";
import "./flow.css";
import "./results.css";

export const metadata: Metadata = {
  title: "ProBio Fit",
  description: "조건별 프로바이오틱스 균주 근거 안내",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

// NFR-1: 입력 전에 KB를 받아 둔다. fetch 기본값(same-origin 자격 증명)과 맞추려고 anonymous.
// 웹폰트는 쓰지 않는다(시스템 글꼴, 폰트 요청 0).
export default function RootLayout({ children }: { children: ReactNode }) {
  preload(KB_URL, { as: "fetch", crossOrigin: "anonymous" });
  return (
    <html lang="ko">
      <body>{children}</body>
    </html>
  );
}
