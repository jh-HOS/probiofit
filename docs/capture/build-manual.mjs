// 사용설명서 DOCX 생성. 목차·쪽 번호 필드는 Word로 PDF를 만들 때 갱신한다(export-office.ps1).
// 사용: node docs/capture/build-manual.mjs <출력 docx>
import { readFileSync, writeFileSync } from "node:fs";
import { AlignmentType, Document, Footer, Header, ImageRun, Packer, Paragraph, TableOfContents, TextRun } from "docx";
import { C, footer, header, numbering, render, styles } from "./docx-kit.mjs";
import { chaptersA, F } from "./manual-content-a.mjs";
import { chaptersB } from "./manual-content-b.mjs";

const out = process.argv[2];
if (!out) throw new Error("출력 docx 경로가 필요합니다");

const cover = (() => {
  const img = readFileSync(F("F01_start-mark_m").replace("F01_start-mark_m", "F02_info-view_m"));
  const start = readFileSync(F("F04_result-view_m"));
  const pic = (data, alt) => new ImageRun({ type: "png", data, transformation: { width: 210, height: 455 }, altText: { name: alt, title: alt, description: alt } });
  return [
    new Paragraph({ spacing: { before: 600, after: 120 }, children: [new TextRun({ text: "ProBio Fit", size: 30, bold: true, color: C.p })] }),
    new Paragraph({ spacing: { after: 160, line: 300 }, children: [new TextRun({ text: "사용설명서", size: 64, bold: true, color: C.ink })] }),
    new Paragraph({ spacing: { after: 480 }, children: [new TextRun({ text: "내 관심 영역에 맞는 식약처 인정 유산균을 찾는 방법", size: 28, color: C.sub })] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 480 }, children: [pic(img, "정보 입력 화면(모바일)"), new TextRun("      "), pic(start, "결과 화면(모바일)")] }),
    new Paragraph({ spacing: { after: 40 }, children: [new TextRun({ text: "문서 기준일 2026-12-17 · 버전 1.0 · 지식베이스 0.1.0", size: 21, color: C.sub })] }),
    new Paragraph({ children: [new TextRun({ text: "대상: 처음 쓰는 19세 이상 사용자 (운영자용 내용은 부록 A)", size: 21, color: C.sub })] }),
  ];
})();

const toc = [
  new Paragraph({ pageBreakBefore: true, spacing: { after: 200 }, children: [new TextRun({ text: "목차", size: 40, bold: true, color: C.p })] }),
  new TableOfContents("목차", { hyperlink: true, headingStyleRange: "1-2" }),
];

const ctx = { inst: 0 };
const body = [...chaptersA, ...chaptersB].flatMap((b) => render(b, ctx));

const doc = new Document({
  creator: "ProBio Fit",
  title: "ProBio Fit 사용설명서",
  description: "ProBio Fit 사용설명서 v1.0 (2026-12-17, KB 0.1.0)",
  styles,
  numbering,
  features: { updateFields: true },
  sections: [{
    properties: {
      titlePage: true,
      page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1020, right: 1020, header: 560, footer: 560 } },
    },
    headers: { default: header, first: new Header({ children: [new Paragraph("")] }) },
    footers: { default: footer, first: new Footer({ children: [new Paragraph("")] }) },
    children: [...cover, ...toc, ...body],
  }],
});
writeFileSync(out, await Packer.toBuffer(doc));
console.log(out);
