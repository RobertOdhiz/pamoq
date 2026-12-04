"use client";

import { Field } from "@/components/ui";
import { noAutofill } from "@/components/request-editor";

// "Only new and changed records" for JSON APIs: three names from the API's own documentation.
// pamoq merges by the ID field, remembers the newest changed-at value and sends it as the query
// parameter next time; once a week it reloads everything so deleted records disappear too.
export type IncrementalValue = { enabled: boolean; cursor_field: string; primary_key: string; param: string };
export const EMPTY_INCREMENTAL: IncrementalValue = { enabled: false, cursor_field: "updated_at", primary_key: "id", param: "" };

export function IncrementalEditor({ value, onChange }: { value: IncrementalValue; onChange: (v: IncrementalValue) => void }) {
  const set = (patch: Partial<IncrementalValue>) => onChange({ ...value, ...patch });
  return (
    <fieldset className="flex flex-col gap-3 rounded-lg border border-line p-3">
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5 accent-[var(--accent)]" checked={value.enabled}
          onChange={(e) => set({ enabled: e.target.checked })} />
        <span>
          <span className="font-medium">Only fetch new and changed records</span>
          <span className="block text-xs text-muted">
            Faster syncs for large JSON APIs. Needs a field that changes when a record changes (like <code>updated_at</code>) and an ID field.
            Once a week pamoq reloads everything, so deleted records disappear too. <a className="underline" href="/docs/apis#incremental" target="_blank" rel="noopener noreferrer">How it works</a>
          </span>
        </span>
      </label>
      {value.enabled && (
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Changed-at field" value={value.cursor_field} onChange={(e) => set({ cursor_field: e.target.value })}
            placeholder="updated_at" hint="As it appears in each record." {...noAutofill} />
          <Field label="ID field" value={value.primary_key} onChange={(e) => set({ primary_key: e.target.value })}
            placeholder="id" hint="Identifies a record." {...noAutofill} />
          <Field label="“Changed since” parameter (optional)" value={value.param} onChange={(e) => set({ param: e.target.value })}
            placeholder="updated_since" hint="From the API's docs. Without it, every page is read but only changes are saved." {...noAutofill} />
        </div>
      )}
    </fieldset>
  );
}
