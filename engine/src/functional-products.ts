import { compareCodePoints as compare } from "./rank.ts";

export type FunctionalProduct = [string, string, string, string[]];

const normalize = (s: string) => s.toLowerCase().replace(/\s/g, "");

// Product-level claims do not affect strain card ranking.
export function functionalProducts(
  rows: readonly FunctionalProduct[],
  topics: readonly string[],
  query = "",
  includeOthers = false,
) {
  const needle = normalize(query);
  return rows
    .flatMap(([id, name, maker, tags]) => {
      const matched = topics.filter((d) => tags.includes(d));
      if (!includeOthers && !matched.length) return [];
      if (
        needle &&
        ![name, maker, id].some((s) => normalize(s).includes(needle))
      )
        return [];
      return [{ id, name, maker, matched, tags }];
    })
    .sort(
      (a, b) =>
        b.matched.length - a.matched.length ||
        compare(a.name, b.name) ||
        compare(a.id, b.id),
    );
}
