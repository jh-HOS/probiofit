// 발표자료 PPTX 생성: 본편 10장 + 백업 3장, 발표자 노트 포함. 스토리라인은 기획_목차_스토리라인_20261217_2330.md 3절.
// 사용: node docs/capture/build-deck.mjs <출력 pptx>
import pptxgen from "pptxgenjs";
import { arrow, base, C, CAP, card, FIG, FONT, image, marker, MX, table, text, title, W } from "./deck-kit.mjs";

const out = process.argv[2];
if (!out) throw new Error("출력 pptx 경로가 필요합니다");
const pptx = new pptxgen();
pptx.layout = "LAYOUT_WIDE";
pptx.title = "ProBio Fit 발표자료";
pptx.theme = { headFontFace: FONT, bodyFontFace: FONT };
const N = 10;
const note = (s, sec, script, keep, extra = "") => s.addNotes(`[시간] ${sec}초\n[대본] ${script}\n[기억할 한 문장] ${keep}${extra ? `\n${extra}` : ""}`);
const sub = { fontSize: 20, color: C.sub };

// 1 표지
{
  const s = pptx.addSlide();
  base(s, {});
  s.addText("ProBio Fit", { fontFace: FONT, x: MX, y: 1.0, w: 7, h: 0.5, fontSize: 24, bold: true, color: C.p, margin: 0 });
  title(s, "쏟아지는 건강기능식품 속\n내게 맞는 유산균 찾기", { y: 1.7, h: 2.2, w: 8.1, size: 34 });
  text(s, "로그인 없이 3단계 입력으로 결과를 보는 반응형 웹 서비스", { x: MX, y: 4.1, w: 7.4, h: 0.9, ...sub });
  text(s, "SeSAC 미니 프로젝트 · 2026-12-17 · 지식베이스 0.1.0", { x: MX, y: 6.3, w: 7.4, h: 0.4, fontSize: 14, color: C.sub });
  image(s, CAP("01_start_m"), { x: 8.9, y: 0.6, w: 3.4, h: 6.3 }, { phone: true, alt: "모바일 시작 화면" });
  note(s, 30, "안녕하세요. ProBio Fit을 소개합니다. 유산균 제품은 많은데, 나에게 맞는지 판단할 기준은 부족합니다. 저희는 식약처가 기능성을 인정한 유산균만 골라, 사용자가 고른 관심 영역에 맞춰 보여 주는 웹 서비스를 만들었습니다.",
    "근거는 광고가 아니라 식약처 인정입니다.",
    "[시간 배분] 1 표지 30 · 2 문제 60 · 3 변천 70 · 4 흐름 60 · 5 결과 화면 60 · 6 비교 50 · 7 데모 90 · 8 범위 50 · 9 다음 목표 40 · 10 출처 10 = 520초(8분 40초, 10분 중 87%)");
}

// 2 문제
{
  const s = pptx.addSlide();
  base(s, { kicker: "문제", page: `2 / ${N}` });
  title(s, "친구들의 물음에서 시작된 적합한 유산균 찾기");
  const items = [["제품이 너무 많다", "같은 '유산균'이라도 들어 있는 균주와 기능성이 제품마다 다릅니다."], ["균주 표기가 제각각", "학명·균주명·상품명이 섞여 있어 같은 균주인지 알아보기 어렵습니다."], ["광고와 근거가 다름", "광고 문구만으로는 공적으로 인정된 기능성인지 확인할 수 없습니다."]];
  items.forEach(([h, t], i) => {
    const x = MX + i * 4.1;
    card(s, { x, y: 2.0, w: 3.85, h: 3.2, head: `${i + 1}. ${h}`, lines: [t], size: 20 });
  });
  text(s, "→ 정보가 없는 것이 아니라, 믿고 비교할 공적 기준이 없습니다", { x: MX, y: 5.65, w: W - MX * 2, h: 0.5, fontSize: 22, bold: true, color: C.deep });
  note(s, 60, "사용자가 유산균을 고를 때 막히는 지점은 세 가지입니다. 첫째, 제품이 너무 많고 제품마다 균주와 기능성이 다릅니다. 둘째, 라벨의 균주 표기가 학명, 균주명, 상품명으로 섞여 있어 같은 균주인지조차 알기 어렵습니다. 셋째, 광고 문구가 공적으로 인정된 기능성인지 확인할 방법이 마땅치 않습니다.",
    "문제는 정보가 없는 것이 아니라 믿을 기준이 없는 것입니다.");
}

// 3 변천
{
  const s = pptx.addSlide();
  base(s, { kicker: "아이디어 → MVP", page: `3 / ${N}`, source: "출처: git 이력, docs/probiofit-prd.md 결정 블록(12-14·12-15·12-17), kb/published/kb.json 0.1.0" });
  title(s, "아이디어에서 MVP까지:\n논문 등급 대신 식약처 인정으로 바꿨습니다", { h: 1.3 });
  image(s, FIG("F80_evolution-body"), { x: MX, y: 2.05, w: W - MX * 2, h: 4.85 }, { alt: "최초 PRD와 현재 로컬 빌드 비교 흐름도" });
  note(s, 70, "처음 질문은 '쏟아지는 제품 중 나와 맞는 유산균은?'이었습니다. 12월 9일 승인한 첫 PRD는 논문 근거 등급과 LLM 분류, 웹과 앱을 모두 담았습니다. 이후 세 번 범위를 줄였습니다. 12월 14일 앱은 MVP 이후로, 15일 LLM 기능은 MVP에서 제외했습니다. 제약사 후원 없이 효능이 분명한 균주 문헌을 충분히 모으기 어려웠기 때문입니다. 17일에는 근거 기준을 식약처 인정만으로 바꿨습니다. 그 결과 지금은 카드 48개, 인정 51건, 안전 경고 13개로 동작합니다.",
    "범위를 줄인 대신, 누구나 확인할 수 있는 근거만 남겼습니다.");
}

// 4 흐름
{
  const s = pptx.addSlide();
  base(s, { kicker: "사용 흐름", page: `4 / ${N}` });
  title(s, "3단계 입력이면 결과가 나옵니다");
  const steps = [["F02_info-view_m", "정보 입력", "나이·성별·임신·수유·관심 영역"], ["F03_health-view_m", "현재 건강 상태", "식단·질환·약·안전성 체크"], ["F04_result-view_m", "결과", "관심 영역별 인정 균주 카드"]];
  steps.forEach(([f, h, t], i) => {
    const x = 0.9 + i * 4.15;
    marker(s, x, 1.85, i + 1);
    s.addText([{ text: h, options: { bold: true, breakLine: true, fontSize: 20 } }, { text: t, options: { fontSize: 16, color: C.sub } }], { fontFace: FONT, color: C.ink, x: x + 0.55, y: 1.75, w: 3.3, h: 0.85, margin: 0, valign: "top" });
    image(s, FIG(f), { x, y: 2.8, w: 3.4, h: 4.15 }, { phone: true, alt: `${h} 화면` });
    if (i < 2) arrow(s, x + 3.45, 4.6, 0.6);
  });
  note(s, 60, "사용 흐름은 세 화면입니다. 정보 입력에서 나이, 성별, 임신·수유 여부와 관심 영역을 고릅니다. 현재 건강 상태에서 식단, 질환, 복용 약, 안전성 체크에 답합니다. 그러면 결과 화면에 관심 영역별로 인정 균주 카드가 나옵니다. 회원가입이 없고, 입력값은 브라우저 안에서만 계산에 쓰이며 서버로 보내지 않습니다.",
    "로그인 없이 세 화면이면 끝나고, 입력은 기기 밖으로 나가지 않습니다.");
}

// 5 결과 화면
{
  const s = pptx.addSlide();
  base(s, { kicker: "핵심 화면 · 결과", page: `5 / ${N}` });
  title(s, "관심 영역마다 식약처 인정 균주를\n바로 볼 수 있습니다", { h: 1.3 });
  image(s, FIG("F30_result_d"), { x: MX, y: 2.05, w: 8.3, h: 4.95 }, { frame: true, align: "left", alt: "결과 화면 — 영역 섹션, 인정 라벨, 근거 자세히 보기, 조건 수정에 번호 1~4" });
  const items = [["영역별 섹션", "고른 영역마다 최대 3개"], ["인정 수준 라벨", "균주 수준 · 종 수준"], ["근거 자세히 보기", "인정번호 → 식품안전나라"], ["조건 수정", "입력은 그대로 남음"]];
  items.forEach(([h, t], i) => {
    const y = 2.1 + i * 1.1;
    marker(s, 9.3, y + 0.05, i + 1);
    s.addText([{ text: h, options: { bold: true, fontSize: 22, breakLine: true } }, { text: t, options: { fontSize: 18, color: C.sub } }], { fontFace: FONT, color: C.ink, x: 9.85, y, w: 3.0, h: 0.95, margin: 0, valign: "top" });
  });
  text(s, "실제 화면 · 가상 입력(26세, 장 불편감-배변)", { x: 9.3, y: 6.55, w: 3.5, h: 0.4, fontSize: 12, color: C.sub });
  note(s, 60, "결과 화면입니다. 1번, 고른 관심 영역마다 섹션이 생기고 카드는 영역당 최대 세 개입니다. 2번, 카드의 라벨로 특정 균주가 인정받았는지, 종 전체가 인정받았는지 구분합니다. 순서도 균주 수준이 먼저이고 그다음 이름 순입니다. 3번, 근거 자세히 보기를 누르면 학명, 균주명, 인정번호가 나오고 식품안전나라로 연결됩니다. 4번, 조건 수정으로 돌아가도 입력은 남아 있습니다.",
    "카드 하나에 '무엇이, 어느 수준으로, 어떤 번호로' 인정됐는지가 들어 있습니다.");
}

// 6 비교
{
  const s = pptx.addSlide();
  base(s, { kicker: "차별점", page: `6 / ${N}` });
  title(s, "광고 문구가 아니라 인정번호로 확인합니다");
  card(s, { x: MX, y: 1.95, w: 5.85, h: 3.4, head: "광고·후기로 고를 때", fill: C.gray, lines: ["효과 문구가 제품·광고마다 다름", "균주 표기가 제각각이라 비교가 어려움", "내 상황(임신·복용 약)별 주의 안내 없음"], size: 20 });
  card(s, { x: 6.88, y: 1.95, w: 5.85, h: 3.4, size: 20, head: "ProBio Fit", fill: C.tint, border: C.p, headColor: C.deep, lines: ["식약처 인정번호·인정 수준(균주/종)", "학명·균주명·기탁번호를 카드에서 확인", "입력에 따른 임신·수유·이용 불가 안내"] });
  s.addText("판단 기준을 광고 문구에서 공적 인정번호로 옮겼습니다", { fontFace: FONT, x: MX, y: 5.75, w: W - MX * 2, h: 0.6, fontSize: 26, bold: true, color: C.acc, align: "center", margin: 0 });
  note(s, 50, "기존 방식과 비교하면 차이는 판단 기준입니다. 광고와 후기는 제품마다 표현이 다르고, 내 상황에 맞는 주의 안내가 없습니다. ProBio Fit은 식약처 인정번호와 인정 수준을 보여 주고, 임신·수유 중이면 안내를 붙이며, 안전성 체크에 해당하면 아예 정보를 제공하지 않습니다.",
    "누구나 같은 번호로 다시 확인할 수 있다는 것이 핵심입니다.");
}

// 7 데모
{
  const s = pptx.addSlide();
  base(s, { kicker: "데모", page: `7 / ${N}` });
  title(s, "데모: 26세·장 건강 관심 사용자의 결과를 1분 안에");
  const flow = [["F01_start-mark_m", "[시작하기]"], ["F02_info-view_m", "26·여·장 불편감-배변\n→ [다음]"], ["F03_health-view_m", "유당 민감·안전성 '아니오'\n→ [결과 보기]"], ["F04_result-view_m", "첫 카드\n[근거 자세히 보기]"]];
  flow.forEach(([f, t], i) => {
    const x = MX + i * 3.1;
    image(s, FIG(f), { x: x + 0.45, y: 1.85, w: 1.9, h: 3.4 }, { phone: true, alt: t });
    marker(s, x, 5.45, i + 1, 0.38);
    text(s, t, { x: x + 0.5, y: 5.42, w: 2.55, h: 0.9, fontSize: 16 });
  });
  text(s, "성공 조건: '장 불편감-배변' 섹션에 Bacillus coagulans SNZ 1969 카드 · 실패하면 백업 B1~B3", { x: MX, y: 6.45, w: W - MX * 2, h: 0.4, fontSize: 14, color: C.sub });
  note(s, 90, "이제 직접 보여 드리겠습니다. 가상의 26세 여성, 장 불편감이 고민인 사용자입니다. 시작하기를 누르고, 나이 26, 여성, 해당 없음, 장 불편감-배변을 고른 뒤 다음을 누릅니다. 식단은 유당 민감, 질환과 약은 없음, 안전성 체크는 모두 아니오로 답하고 결과 보기를 누릅니다. 장 불편감-배변 섹션의 첫 카드에서 근거 자세히 보기를 열면 인정번호가 보입니다.",
    "1분 안에 입력부터 인정번호 확인까지 끝납니다.",
    "[클릭 순서] ① 시작하기 ② 나이 26 입력 → 여 → 해당 없음 → 장 불편감-배변 → 다음 ③ 유당 민감 → 질환 없음 → 약 없음 → 최근 대수술 아니오 → 안전성 5개 아니오 → 결과 보기 ④ 첫 카드 근거 자세히 보기\n[성공 조건] 섹션 제목 '장 불편감-배변', 첫 카드 'Bacillus coagulans SNZ 1969', 라벨 '균주 수준 인정 · 개별인정', 펼치면 '원료 인정(2023-34)'\n[실패 시] 네트워크·화면 문제면 백업 11장(B1 입력) → 12장(B2 결과) → 13장(B3 카드 상세)으로 같은 순서를 설명");
}

// 8 범위
{
  const s = pptx.addSlide();
  base(s, { kicker: "현재 범위", page: `8 / ${N}`, source: "기준: main 4c74c19 로컬 빌드, 지식베이스 0.1.0, 2026-12-17" });
  title(s, "지금 시연 가능한 범위와 아직 아닌 범위");
  table(s, ["상태", "기능"], [
    ["✓ 실행 확인", "3단계 입력 → 결과 · 균주 카드와 인정번호 상세 · 임신·수유/이용 불가/카드 없음 안내 · 하단 탭 · 데이터 오류 처리 · 관리자 대시보드 열람"],
    ["△ 부분 구현", "카드의 인정 문구(인정 51건 모두 미포함 → 식품안전나라 조회 안내로 대체) · 콜레스테롤 관심 카드 0개"],
    ["○ 예정", "제품 매칭(기본 OFF) · iOS·Android 앱(MVP 이후) · LLM 논문 분류(MVP에서 제외) · 문헌 근거(별도 결정)"],
    ["? 확인 불가", "공개 사이트의 현재 버전(자동 배포 꺼짐) · 문의 메일 주소(미설정)"],
  ], { y: 1.95, colW: [2.4, W - MX * 2 - 2.4], rowH: [0.6, 1.1, 1.1, 1.1, 0.8], size: 20 });
  note(s, 50, "솔직하게 범위를 말씀드리겠습니다. 오늘 보신 입력부터 결과, 안내 문구, 관리자 화면까지는 실제로 동작을 확인했습니다. 다만 카드 안의 인정 문구는 아직 비어 있어 식품안전나라에서 인정번호로 확인하도록 안내하고, 콜레스테롤 관심 영역은 카드가 없습니다. 제품 매칭과 앱은 다음 단계입니다.",
    "동작하는 것과 아직인 것을 나눠서 보여 드렸습니다.");
}

// 9 다음 목표
{
  const s = pptx.addSlide();
  base(s, { kicker: "다음 단계", page: `9 / ${N}` });
  title(s, "다음 목표 3가지");
  const goals = [["인정 문구 51건\n채우기", "식품안전나라 원문과 대조해 카드에 싣기"], ["콜레스테롤 관심\n카드 확보", "해당 기능성 인정 원료를 지식베이스에 연결"], ["제품 매칭 ON 검토", "원재료 연결 검증을 마친 뒤 켜기"]];
  goals.forEach(([h, t], i) => card(s, { x: MX + i * 4.1, y: 2.0, w: 3.85, h: 3.2, head: `${i + 1}. ${h}`, lines: [t], size: 20 }));
  text(s, "시점: 미정(MVP 발표 뒤 결정)", { x: MX, y: 5.6, w: 6, h: 0.45, fontSize: 18, color: C.sub });
  note(s, 40, "다음 목표는 세 가지입니다. 첫째, 비어 있는 인정 문구 51건을 원문과 대조해 채웁니다. 둘째, 콜레스테롤 관심 영역에 카드를 확보합니다. 셋째, 제품과 균주 연결 검증을 마치면 제품 매칭을 켜는 것을 검토합니다. 시점은 아직 정하지 않았습니다.",
    "먼저 빈칸을 채우고, 그다음 제품으로 넓힙니다.");
}

// 10 출처
{
  const s = pptx.addSlide();
  base(s, { kicker: "출처", page: `10 / ${N}` });
  title(s, "출처");
  table(s, ["항목", "내용"], [
    ["기능성 인정 데이터", "식품의약품안전처 고시형·개별인정형 기능성 원료 → 지식베이스 0.1.0(2026-12-17 발행)"],
    ["요구사항·결정", "프로젝트 저장소 docs/probiofit-prd.md, main 4c74c19"],
    ["화면 캡처", "2026-12-17 로컬 빌드, Playwright Chromium, 데스크톱 1280×800·모바일 390×844, 가상 입력"],
    ["변천 다이어그램", "git 이력과 PRD 결정 블록(12-09 승인, 12-14·12-15·12-17 결정)"],
  ], { y: 1.95, colW: [2.8, W - MX * 2 - 2.8], rowH: [0.6, 1.0, 0.8, 1.0, 0.8], size: 20 });
  note(s, 10, "자료 출처는 화면과 같습니다. 감사합니다. 질문 받겠습니다.", "모든 수치는 지식베이스 0.1.0 기준입니다.");
}

// B1~B3 백업
const backups = [
  ["B1", "데모 백업 ① 입력: 정보 입력 → 현재 건강 상태", (s) => {
    image(s, FIG("F10_info-a_m"), { x: MX, y: 1.85, w: 3.9, h: 5.1 }, { frame: true, alt: "정보 입력 — 나이·성별·임신·수유" });
    image(s, FIG("F11_info-b_m"), { x: 4.7, y: 1.85, w: 3.9, h: 5.1 }, { frame: true, alt: "정보 입력 — 관심 영역과 다음" });
    image(s, FIG("F13_health-b_m"), { x: 8.8, y: 1.85, w: 3.9, h: 5.1 }, { frame: true, alt: "현재 건강 상태 — 안전성 체크와 결과 보기" });
  }, "데모가 막히면 이 화면으로 설명합니다. 나이 26, 여성, 해당 없음, 장 불편감-배변을 고르고 다음을 누릅니다. 다음 화면에서 안전성 체크를 모두 아니오로 두고 결과 보기를 누릅니다."],
  ["B2", "데모 백업 ② 결과: 장 불편감-배변 섹션", (s) => image(s, CAP("08_result-top_d"), { x: MX, y: 1.85, w: W - MX * 2, h: 5.1 }, { frame: true, alt: "결과 화면 데스크톱" }),
    "결과 화면입니다. 장 불편감-배변 섹션 첫 카드가 Bacillus coagulans SNZ 1969이고 균주 수준 인정 라벨이 붙어 있습니다."],
  ["B3", "데모 백업 ③ 카드 상세: 인정번호 확인", (s) => image(s, FIG("F31_card-detail_d"), { x: MX, y: 1.85, w: W - MX * 2, h: 5.1 }, { frame: true, alt: "카드 상세 — 기탁번호, 인정번호, 식품안전나라 링크에 번호 1~3" }),
    "근거 자세히 보기를 연 상태입니다. 1번 기탁번호가 없으면 균주 번호 미확인, 2번 원료 인정(2023-34), 3번 식품안전나라 링크로 인정번호를 조회합니다."],
];
for (const [id, t, draw, script] of backups) {
  const s = pptx.addSlide();
  base(s, { kicker: "백업", page: id });
  title(s, t);
  draw(s);
  note(s, 30, script, "백업은 데모와 같은 순서·같은 입력입니다.");
}

await pptx.writeFile({ fileName: out });
console.log(out);
