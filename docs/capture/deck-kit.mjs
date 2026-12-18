// 발표자료 공통 부품(pptxgenjs, LAYOUT_WIDE 13.333×7.5in). 토큰은 docs/design-tokens.md.
import { readFileSync } from "node:fs";

export const C = { p: "4648D4", tint: "E0E7FF", deep: "312E81", acc: "C2255C", ink: "1E293B", sub: "475569", line: "E2E8F0", bg: "F8FAFC", white: "FFFFFF", gray: "F1F5F9", ok: "15803D", okbg: "ECFDF3", warn: "B45309", warnbg: "FFF4D6", info: "1D4ED8", infobg: "EFF6FF" };
export const FONT = "Malgun Gothic";
export const W = 13.333, H = 7.5, MX = 0.6;
const T = { fontFace: FONT, color: C.ink, margin: 0 };

const STAMP = "20261217_2330";
const ROOT = new URL("../../docs/deliverables/", import.meta.url).pathname.replace(/^\/(\w:)/, "$1");
export const FIG = (n) => `${ROOT}captures/figures/${n}_${STAMP}.png`;
export const CAP = (n) => `${ROOT}captures/${n}_${STAMP}.png`;

function pngRatio(file) {
  const b = readFileSync(file);
  return b.readUInt32BE(16) / b.readUInt32BE(20);
}

/** 바탕·머리말(오른쪽 위)·쪽 번호. */
export function base(s, { kicker, page, source }) {
  s.background = { color: C.bg };
  if (kicker) s.addText(kicker, { ...T, x: W - MX - 4, y: 0.2, w: 4, h: 0.32, fontSize: 14, bold: true, color: C.p, align: "right" });
  if (page) s.addText(page, { ...T, x: W - MX - 2, y: H - 0.5, w: 2, h: 0.3, fontSize: 12, color: C.sub, align: "right" });
  if (source) s.addText(source, { ...T, x: MX, y: H - 0.5, w: W - MX * 2 - 2.2, h: 0.3, fontSize: 12, color: C.sub });
}

/** 결론 문장 제목(32pt Bold). 두 줄까지 허용. */
export function title(s, text, { y = 0.62, h = 1.25, w = W - MX * 2, size = 32 } = {}) {
  s.addText(text, { ...T, x: MX, y, w, h, fontSize: size, bold: true, valign: "top", lineSpacingMultiple: 1.05 });
}

export function text(s, str, o) {
  s.addText(str, { ...T, fontSize: 20, valign: "top", ...o });
}

/** 그림을 상자 안에 비율 유지로 맞춰 넣는다. frame: 흰 판 + 1px 선, phone: 기기 프레임. 실제 놓인 위치를 돌려준다. */
export function image(s, file, box, { frame = false, phone = false, align = "center", alt = "" } = {}) {
  const r = pngRatio(file);
  let w = box.w, h = w / r;
  if (h > box.h) { h = box.h; w = h * r; }
  const x = align === "left" ? box.x : box.x + (box.w - w) / 2, y = box.y + (box.h - h) / 2;
  if (phone) {
    const b = 0.09;
    s.addShape("roundRect", { x: x - b, y: y - b, w: w + b * 2, h: h + b * 2, fill: { color: C.ink }, line: { color: C.ink }, rectRadius: 0.22 });
  } else if (frame) {
    s.addShape("rect", { x: x - 0.02, y: y - 0.02, w: w + 0.04, h: h + 0.04, fill: { color: C.white }, line: { color: C.line, width: 1 } });
  }
  s.addImage({ path: file, x, y, w, h, altText: alt });
  return { x, y, w, h };
}

/** 강조색 원형 번호(클릭 위치·단계 번호 전용). */
export function marker(s, x, y, n, d = 0.42) {
  s.addShape("ellipse", { x, y, w: d, h: d, fill: { color: C.acc }, line: { color: C.white, width: 1.5 } });
  s.addText(String(n), { ...T, x, y, w: d, h: d, fontSize: d > 0.4 ? 18 : 14, bold: true, color: C.white, align: "center", valign: "middle" });
}

/** 둥근 카드: 머리말 + 본문 줄들. */
export function card(s, { x, y, w, h, head, lines, fill = C.white, border = C.line, headColor = C.ink, size = 18 }) {
  s.addShape("roundRect", { x, y, w, h, fill: { color: fill }, line: { color: border, width: border === C.line ? 1 : 2 }, rectRadius: 0.12 });
  // 머리말은 두 줄까지 들어가는 칸을 따로 둬 본문과 겹치지 않게 한다
  if (head) s.addText(head, { ...T, x: x + 0.3, y: y + 0.25, w: w - 0.6, h: 0.85, fontSize: 22, bold: true, color: headColor, valign: "top" });
  const body = lines.map((t) => ({ text: t, options: { breakLine: true, bullet: lines.length > 1 ? { indent: 18 } : false, paraSpaceAfter: 10 } }));
  s.addText(body, { ...T, x: x + 0.3, y: y + (head ? 1.2 : 0.3), w: w - 0.6, h: h - (head ? 1.4 : 0.5), fontSize: size, color: C.ink, valign: "top" });
}

/** 표(머리글 옅은 주색). rows는 문자열 배열의 배열. */
export function table(s, head, rows, { x = MX, y = 1.8, w = W - MX * 2, colW, rowH, size = 16 } = {}) {
  const cell = (t, h) => ({ text: t, options: { fontFace: FONT, fontSize: h ? size : size, bold: h, color: h ? C.deep : C.ink, fill: { color: h ? C.tint : C.white }, valign: "middle", margin: [4, 8, 4, 8] } });
  s.addTable([head.map((t) => cell(t, true)), ...rows.map((r) => r.map((t) => cell(t, false)))], { x, y, w, colW, rowH, border: { type: "solid", pt: 1, color: C.line }, autoPage: false });
}

export function arrow(s, x, y, w = 0.5) {
  s.addText("→", { ...T, x, y, w, h: 0.6, fontSize: 30, bold: true, color: C.p, align: "center", valign: "middle" });
}
