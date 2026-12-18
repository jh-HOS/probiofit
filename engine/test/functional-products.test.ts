import { expect, test } from "vitest";
import {
  type FunctionalProduct,
  functionalProducts,
} from "../src/functional-products";

const rows: FunctionalProduct[] = [
  ["1", "가 제품", "유산균", ["D1"]],
  ["2", "나 제품", "복합", ["D4", "D1"]],
  ["3", "기타", "업체", ["모발"]],
  ["4", "체지방 제품", "업체", []],
];
test("신고 기능성만으로 일치 영역 수를 비교하고 제품명으로 효능을 추론하지 않는다", () => {
  expect(functionalProducts(rows, ["D1", "D4"]).map((r) => r.id)).toEqual([
    "2",
    "1",
  ]);
  expect(functionalProducts(rows, ["D4"], "체지방")).toEqual([]);
  expect(functionalProducts(rows, ["모발"], "업체").map((r) => r.id)).toEqual([
    "3",
  ]);
  expect(functionalProducts(rows, ["D1"], "4", true)[0]?.matched).toEqual([]);
});
