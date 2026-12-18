import type { Kb } from "@probiofit/engine";
import defaults from "../../../kb/display-defaults.json";

type Setting = NonNullable<Kb["display"]>[number] & { text: string };

export function displaySettings(kb: Kb) {
  const rows = new Map<string, Setting>(defaults.map((row) => [row.id, row]));
  for (const row of kb.display ?? []) {
    const base = rows.get(row.id);
    if (base) rows.set(row.id, { ...base, ...row });
  }
  function setting(id: string) {
    const row = rows.get(id);
    if (!row) throw new Error(`표시 항목 없음: ${id}`);
    return row;
  }
  function ordered<T extends string>(ids: readonly T[], prefix = "") {
    return [...ids].sort(
      (a, b) =>
        (setting(prefix + a).order ?? 0) - (setting(prefix + b).order ?? 0),
    );
  }
  return { setting, ordered };
}
