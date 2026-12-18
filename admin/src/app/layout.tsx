import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

// localhost 전용 관리자 대시보드(부록 C.2). 검색 엔진 색인 금지.
export const metadata: Metadata = {
  title: "ProBio Fit 관리",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko">
      <body>{children}</body>
    </html>
  );
}
