// 사용설명서 DOCX 공통 부품: 스타일·머리글·바닥글·블록 → docx 요소 변환. 토큰은 docs/design-tokens.md.
import { readFileSync } from "node:fs";
import {
  AlignmentType, BorderStyle, Footer, Header, ImageRun, LevelFormat, PageNumber, Paragraph,
  ShadingType, Table, TableCell, TableRow, TextRun, WidthType,
} from "docx";

export const C = { p: "4648D4", tint: "E0E7FF", deep: "312E81", acc: "C2255C", ink: "1E293B", sub: "475569", line: "E2E8F0", info: "1D4ED8", infobg: "EFF6FF", ok: "15803D", okbg: "ECFDF3", warn: "B45309", warnbg: "FFF4D6", bad: "B91C1C", badbg: "FEF2F2" };
// Word가 사용자 단위로 설치된 Pretendard를 못 읽어(Word 글꼴 목록에 없음) 대체 서체 맑은 고딕을 쓴다.
export const FONT = { ascii: "Malgun Gothic", eastAsia: "Malgun Gothic", hAnsi: "Malgun Gothic", cs: "Malgun Gothic" };
const BODY_W = 9866; // A4 11906 - 좌우 18mm(1020) × 2, DXA
export const BODY_PX = 657; // 본문 폭(96dpi 픽셀)

export const styles = {
  default: { document: { run: { font: FONT, size: 21, color: C.ink }, paragraph: { spacing: { line: 360, after: 80 } } } },
  paragraphStyles: [
    { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: FONT, size: 40, bold: true, color: C.p }, paragraph: { spacing: { before: 0, after: 200 }, keepNext: true, pageBreakBefore: true, outlineLevel: 0 } },
    { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: FONT, size: 30, bold: true, color: C.ink }, paragraph: { spacing: { before: 280, after: 120 }, keepNext: true, outlineLevel: 1 } },
    { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: FONT, size: 24, bold: true, color: C.deep }, paragraph: { spacing: { before: 200, after: 80 }, keepNext: true, outlineLevel: 2 } },
    { id: "TOC1", name: "toc 1", basedOn: "Normal", next: "Normal", run: { font: FONT, size: 22, bold: true }, paragraph: { spacing: { before: 120, after: 40 } } },
    { id: "TOC2", name: "toc 2", basedOn: "Normal", next: "Normal", run: { font: FONT, size: 20 }, paragraph: { indent: { left: 360 }, spacing: { after: 20 } } },
    { id: "Caption", name: "Caption", basedOn: "Normal", run: { font: FONT, size: 17, color: C.sub }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 40, after: 200 } } },
  ],
};

/** 단계 번호: 장마다 instance로 1부터 다시 센다. 번호는 강조색 굵게(마커와 같은 색). */
export const numbering = {
  config: [
    { reference: "steps", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { run: { font: FONT, bold: true, color: C.acc }, paragraph: { indent: { left: 400, hanging: 400 } } } }] },
    { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 360, hanging: 260 } } } }] },
  ],
};

export const header = new Header({ children: [new Paragraph({ border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: C.line, space: 4 } }, children: [new TextRun({ text: "ProBio Fit 사용설명서", size: 17, color: C.sub, font: FONT })] })] });
export const footer = new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT, " / ", PageNumber.TOTAL_PAGES], size: 17, color: C.sub, font: FONT })] })] });

/** "[버튼]" 표기를 굵은 진한 보조색으로 바꾼 런 목록. */
export function runs(text, base = {}) {
  return text.split(/(\[[^\]]+\])/).filter(Boolean).map((t) =>
    t.startsWith("[") ? new TextRun({ ...base, text: t, bold: true, color: C.deep }) : new TextRun({ ...base, text: t }));
}

function pngSize(file) {
  const b = readFileSync(file);
  return { w: b.readUInt32BE(16), h: b.readUInt32BE(20), data: b };
}
function image(file, widthPx, alt) {
  const { w, h, data } = pngSize(file);
  return new ImageRun({ type: "png", data, transformation: { width: widthPx, height: Math.round((h / w) * widthPx) }, altText: { name: alt, title: alt, description: alt } });
}

const none = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
const noBorders = { top: none, bottom: none, left: none, right: none };
const frame = { style: BorderStyle.SINGLE, size: 4, color: C.line };

/** 그림 한 장: 1px 회색 테두리(표 셀 테두리로), 캡션과 같은 페이지에 둔다. */
function figure(file, widthPx, alt, caption) {
  const w = Math.round((widthPx / BODY_PX) * BODY_W);
  return [
    new Table({ alignment: AlignmentType.CENTER, width: { size: w, type: WidthType.DXA }, columnWidths: [w], rows: [new TableRow({ cantSplit: true, children: [new TableCell({ width: { size: w, type: WidthType.DXA }, borders: { top: frame, bottom: frame, left: frame, right: frame }, margins: { top: 0, bottom: 0, left: 0, right: 0 }, children: [new Paragraph({ keepNext: true, spacing: { after: 0, line: 240 }, children: [image(file, widthPx - 2, alt)] })] })] })] }),
    new Paragraph({ style: "Caption", children: [new TextRun(caption)] }),
  ];
}

/** 캡처 여러 장 한 줄(두 장이면 각 본문 폭 약 45%, 네 장이면 약 23%). */
function pair(items, imgPx = items.length > 2 ? 150 : 296) {
  const col = Math.floor(BODY_W / items.length);
  return [new Table({ width: { size: col * items.length, type: WidthType.DXA }, columnWidths: items.map(() => col), borders: { ...noBorders, insideHorizontal: none, insideVertical: none }, rows: [new TableRow({ cantSplit: true, children: items.map(([file, alt, caption]) => new TableCell({ width: { size: col, type: WidthType.DXA }, borders: noBorders, verticalAlign: "top", children: [new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, spacing: { after: 0, line: 240 }, children: [image(file, imgPx, alt)] }), new Paragraph({ style: "Caption", children: [new TextRun(caption)] })] })) })] })];
}

const BOX = { info: [C.info, C.infobg, "ⓘ", "참고"], ok: [C.ok, C.okbg, "✓", "이렇게 보이면 성공"], warn: [C.warn, C.warnbg, "△", "주의"], bad: [C.bad, C.badbg, "⊘", "경고"] };
/** 팁·주의·경고 상자: 아이콘 + 머리말 + 색 띠(왼쪽 굵은 선). 색만으로 구분하지 않는다. */
function box(kind, text, title) {
  const [fg, bg, icon, head] = BOX[kind];
  const side = { style: BorderStyle.SINGLE, size: 4, color: bg };
  return [new Table({ width: { size: BODY_W, type: WidthType.DXA }, columnWidths: [BODY_W], rows: [new TableRow({ cantSplit: true, children: [new TableCell({ width: { size: BODY_W, type: WidthType.DXA }, shading: { type: ShadingType.CLEAR, fill: bg, color: "auto" }, borders: { top: side, bottom: side, right: side, left: { style: BorderStyle.SINGLE, size: 36, color: fg } }, margins: { top: 100, bottom: 100, left: 200, right: 200 }, children: [new Paragraph({ spacing: { after: 40 }, children: [new TextRun({ text: `${icon} ${title ?? head}`, bold: true, color: fg })] }), ...[].concat(text).map((t) => new Paragraph({ spacing: { after: 0 }, children: runs(t) }))] })] })] }), new Paragraph({ spacing: { after: 60 }, children: [] })];
}

/** 표: 머리글 행 반복·옅은 주색 배경. widths는 비율(합 100). */
export function table(head, rows, widths) {
  const cols = widths.map((p) => Math.round((p / 100) * BODY_W));
  cols[cols.length - 1] += BODY_W - cols.reduce((a, b) => a + b, 0);
  const cell = (t, i, h) => new TableCell({ width: { size: cols[i], type: WidthType.DXA }, shading: h ? { type: ShadingType.CLEAR, fill: C.tint, color: "auto" } : undefined, margins: { top: 60, bottom: 60, left: 100, right: 100 }, borders: { top: frame, bottom: frame, left: frame, right: frame }, children: [new Paragraph({ spacing: { after: 0, line: 300 }, alignment: /^[\d.,%:\s~·-]+$/.test(t) ? AlignmentType.RIGHT : AlignmentType.LEFT, children: runs(t, h ? { bold: true, color: C.deep, size: 19 } : { size: 19 }) })] });
  return [new Table({ width: { size: BODY_W, type: WidthType.DXA }, columnWidths: cols, rows: [new TableRow({ tableHeader: true, cantSplit: true, children: head.map((t, i) => cell(t, i, true)) }), ...rows.map((r) => new TableRow({ cantSplit: true, children: r.map((t, i) => cell(t, i, false)) }))] }), new Paragraph({ spacing: { after: 80 }, children: [] })];
}

/** 블록 하나를 docx 요소 배열로. step은 장마다 instance 번호를 받는다. */
export function render(b, ctx) {
  if (b.h1) return [new Paragraph({ heading: "Heading1", children: [new TextRun(b.h1)] })];
  if (b.h2) return [new Paragraph({ heading: "Heading2", children: [new TextRun(b.h2)] })];
  if (b.h3) return [new Paragraph({ heading: "Heading3", children: [new TextRun(b.h3)] })];
  if (b.p) return [new Paragraph({ children: runs(b.p) })];
  if (b.bullets) return b.bullets.map((t) => new Paragraph({ numbering: { reference: "bullets", level: 0 }, spacing: { after: 40 }, children: runs(t) }));
  if (b.meta) return table(["할 수 있는 것", "예상 시간", "준비물"], [b.meta], [56, 16, 28]);
  if (b.path) return [new Paragraph({ children: [new TextRun({ text: "메뉴 경로: ", color: C.sub }), ...runs(b.path, { bold: true })] })];
  if (b.steps) { ctx.inst += 1; return b.steps.map((t, i) => new Paragraph({ numbering: { reference: "steps", level: 0, instance: ctx.inst }, keepNext: i < b.steps.length - 1 || b.keepNext, spacing: { after: 60 }, children: runs(t) })); }
  if (b.img) return figure(b.img, b.w ?? BODY_PX, b.alt, b.cap);
  if (b.pair) return pair(b.pair);
  if (b.box) return box(b.box, b.text, b.title);
  if (b.table) return table(b.table.head, b.table.rows, b.table.widths);
  if (b.next) return [new Paragraph({ spacing: { before: 120 }, children: [new TextRun({ text: "다음에 할 일: ", bold: true, color: C.p }), ...runs(b.next)] })];
  throw new Error(`알 수 없는 블록: ${JSON.stringify(b)}`);
}
