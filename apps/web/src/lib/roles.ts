import type { ColumnRole } from "@/lib/api";

// How pamoq names each kind of column for people
export const ROLE_LABELS: Record<ColumnRole, string> = {
  measure: "Amount", category: "Category", date: "Date", identifier: "ID",
  contact: "Contact", free_text: "Notes", ignore: "Not useful",
};
export const ANALYSED_ROLES: ColumnRole[] = ["measure", "category", "date"];
