// J5 결과 일치표: 시나리오 × 채널(로컬 브라우저 + 실기기) 판정을 마크다운으로 쓴다.
// 실기기 열은 --device로 받은 결과 파일이 없으면 "보류"다(H5·H6, mobile/README.md J5 절차).

/** 시나리오 ID → NFR-12 범주. 모든 시나리오는 제품 OFF(제품 섹션 0)도 함께 본다. */
export function categoryOf(id) {
  if (id.startsWith("hs-")) return id.includes("pregnancy") ? "HS·임신" : "HS";
  if (id.startsWith("ag-")) return "AG";
  if (id.startsWith("empty-"))
    return id.includes("pregnancy") ? "빈 결과·임신" : "빈 결과";
  if (id.startsWith("p3-")) return "임신 고정 안내";
  return "페르소나";
}

/** 기대 화면을 한 줄로 줄인다. */
export function summarize(want) {
  const v = want.view;
  if (v.result === "ok")
    return v.sections
      .map(
        (s) =>
          `${s.domain}: ${s.cards.map((c) => `${c[0]} ${c[1]}`).join(", ") || "카드 0"}`,
      )
      .join(" / ");
  if (v.result === "empty") return `빈 결과(${v.reason})`;
  if (v.result === "adult_only") return "나이 18 → 성인 알림·다음 꺼짐";
  return `${v.result}(경고 ${v.texts.length}개)`;
}

/** 화면 읽기 결과와 기대값을 비교해 어긋난 항목 이름을 돌려준다(빈 배열이면 일치). */
export function diff(want, got) {
  if (!got) return ["결과 없음"];
  return ["view", "warnings", "products"].filter(
    (k) => JSON.stringify(want[k]) !== JSON.stringify(got[k]),
  );
}

const cell = (r) => {
  if (r === undefined) return "보류";
  return r.length === 0 ? "일치" : `불일치(${r.join("·")})`;
};

/**
 * columns: [{ name, results: Map(id → diff 배열) | null }], null이면 보류 열.
 * meta: { date, commit, kbVersion, kbSha, command, devices: [{name, info}] }.
 */
export function renderTable({ scenarios, wants, columns, meta, checklist }) {
  const head = [
    "시나리오",
    "범주",
    "기대(엔진 골든)",
    ...columns.map((c) => c.name),
  ];
  const rows = scenarios.map(({ id }) => [
    id,
    categoryOf(id),
    summarize(wants.get(id)),
    ...columns.map((c) => cell(c.results?.get(id))),
  ]);
  const ran = columns.filter((c) => c.results);
  const bad = ran.flatMap((c) =>
    [...c.results].filter(([, r]) => r.length).map(([id]) => `${c.name} ${id}`),
  );
  const pending = columns.filter((c) => !c.results).map((c) => c.name);
  const line = (cells) => `| ${cells.join(" | ")} |`;
  const deviceLines = meta.devices.length
    ? meta.devices.map((d) => `- ${d.name}: ${d.info}`).join("\n")
    : "- 없음(실기기 실행 보류)";
  const steps = checklist
    .map(({ id, steps: s }) => `| ${id} | ${s.join(" → ")} |`)
    .join("\n");
  return `# J5 세 채널 골든 비교 기록

- 실행: ${meta.date}
- 커밋: ${meta.commit}
- 명령: \`${meta.command}\`
- KB: 골든 KB ${meta.kbVersion} (sha256 ${meta.kbSha.slice(0, 12)}), 모든 열이 같은 KB 버전이어야 비교한다(NFR-12)
- 범위: 로컬 열은 E5 채널 산출물(웹 \`dist/channels/web\`, 앱 래퍼에 복사된 Android·iOS public)에 골든 KB를 붙여 같은 엔진의 브라우저로 연 결과다(네이티브 WebView 아님). 실기기 열은 H5·H6에서 채운다.
- 판정: 결과 화면(섹션·카드 순서·등급·빈 결과 사유·차단 문구·KB 버전), 경고 위치·문구, 제품 섹션 0개(제품 OFF)를 엔진 골든 기대값과 비교
- 결과: **${bad.length ? `불일치 ${bad.length}건` : "실행한 열 모두 일치"}**${pending.length ? `, 보류 열: ${pending.join(", ")}` : ""}

실기기:
${deviceLines}

${line(head)}
${line(head.map(() => "---"))}
${rows.map(line).join("\n")}
${bad.length ? `\n불일치:\n${bad.map((b) => `- ${b}`).join("\n")}\n` : ""}
## 실기기 입력 순서

로컬 웹 채널 화면에서 읽은 선택지 이름이다. 시작 → 정보 입력 → 현재 건강 상태에서 아래 순서로 고른 뒤 결과 화면에서 읽기 식을 실행한다(\`mobile/README.md\` J5).

| 시나리오 | 입력 |
|---|---|
${steps}
`;
}
