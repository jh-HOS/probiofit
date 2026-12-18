import { SiteShell } from "./site-shell";

// 입력부터 결과까지, 이용 안내(G7)까지 이 한 라우트에서 처리한다. 입력 의존 라우트·동적 import 없음(NFR-1).
export default function Home() {
  return (
    <main>
      <h1>ProBio Fit</h1>
      <SiteShell />
    </main>
  );
}
