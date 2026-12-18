import { expect, test } from "vitest";
import { ENGINE_VERSION } from "../src/index";

test("exports a semver engine version", () => {
  expect(ENGINE_VERSION).toMatch(/^\d+\.\d+\.\d+$/);
});
