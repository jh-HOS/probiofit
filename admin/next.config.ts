import type { NextConfig } from "next";

// localhost 전용 관리자 대시보드. 정적 export를 FastAPI가 /admin에서 같은 출처로 서빙한다
// (backend api.py ADMIN_DIR). 서버 기능(API Routes·Server Actions)은 쓰지 않는다.
const nextConfig: NextConfig = {
  output: "export",
  basePath: "/admin",
  poweredByHeader: false,
  reactStrictMode: true,
};

export default nextConfig;
