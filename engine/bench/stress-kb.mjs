// 매칭 측정용 스트레스 KB(F9). 확장 목표 상한(레코드 80, PRD §7.1·OQ-42)보다 크게 잡는다:
// 균주 80(일부 종 수준), 도메인별 인정 균주당 1개씩 320, 제품 30(플래그 ON)·연결 60.
// 경고·메타는 골든 KB 것을 쓴다. 발행용이 아니라 시간 측정용이다(가상 데이터).

const DOMAINS = ["D1", "D2", "D3", "D4"];

export function stressKb(base) {
  const S = base.strains[0];
  const strains = [];
  const approvals = [];
  for (let i = 0; i < 80; i++) {
    const id = `st-${String(i).padStart(3, "0")}`;
    strains.push({
      ...S,
      id,
      display_name: `Strain ${(i * 37) % 80} 가상`,
      strain_designation: i % 8 === 7 ? null : S.strain_designation,
      kb_status: i % 10 === 9 ? "candidate" : "verified",
      contraindication_flags: i % 15 === 0 ? ["yeast"] : [],
    });
    for (const [d, domain] of DOMAINS.entries()) {
      // 균주마다 도메인 인정 하나씩(고시형·개별인정 번갈아)
      approvals.push({
        ...base.approvals[0],
        id: `ap-${id}-${domain}`,
        type: (i + d) % 2 ? "individual" : "notified",
        strain_ids: [id],
        domains: [domain],
      });
    }
  }
  const products = Array.from({ length: 30 }, (_, j) => ({
    report_no: `2026${String(j).padStart(6, "0")}`,
    name: `가상 제품 ${(j * 7) % 30}`,
    company: "가상",
    chng_dt: "2026-12-01",
    strain_id_token_present: j % 3 !== 0,
  }));
  const plinks = Array.from({ length: 60 }, (_, j) => ({
    product_id: products[j % 30].report_no,
    strain_id: `st-${String((j * 11) % 80).padStart(3, "0")}`,
    match_level: j % 4 ? "L1" : "L2",
    publishable: true,
    source: j % 4 === 0 ? "C003_species" : j % 5 ? "C003_token" : "manual",
    manual_source_url:
      j % 4 !== 0 && j % 5 === 0 ? `https://example.org/${j}` : undefined,
    status: "approved",
  }));
  return {
    ...base,
    feature_product_match: true,
    strains,
    approvals,
    products,
    product_strain_links: plinks,
  };
}
