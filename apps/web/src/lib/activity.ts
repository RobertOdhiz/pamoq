"use client";

import { useSyncExternalStore } from "react";

export type ActivityArea = "data" | "connections" | "compare" | "team";
export type ActivityState = "running" | "success" | "error";
type Snapshot = Partial<Record<ActivityArea, ActivityState>>;

let snapshot: Snapshot = {};
const listeners = new Set<() => void>();
const counts: Partial<Record<ActivityArea, number>> = {};
const timers: Partial<Record<ActivityArea, ReturnType<typeof setTimeout>>> = {};
const emit = () => listeners.forEach((listener) => listener());
function set(area: ActivityArea, state?: ActivityState) {
  snapshot = { ...snapshot, [area]: state };
  emit();
}

export function activityArea(path: string, method: string): ActivityArea | null {
  if (["GET", "HEAD", "OPTIONS"].includes(method.toUpperCase())) return null;
  if (path.startsWith("/diagnostics") || path.startsWith("/auth/")) return null;
  if (path.startsWith("/across/") || path.startsWith("/links/") || path.startsWith("/merges/") || path.startsWith("/sql/")) return "compare";
  if (path === "/connections" || path.startsWith("/connections/")) return "connections";
  if (path.startsWith("/workspace/invitations") || path.startsWith("/workspace/members")) return "team";
  if (path.startsWith("/datasets/") || path.startsWith("/uploads/")) return "data";
  return null;
}

export function beginActivity(area: ActivityArea) {
  if (timers[area]) clearTimeout(timers[area]);
  counts[area] = (counts[area] ?? 0) + 1;
  set(area, "running");
}

export function endActivity(area: ActivityArea, success: boolean) {
  counts[area] = Math.max(0, (counts[area] ?? 1) - 1);
  if (counts[area]) return;
  set(area, success ? "success" : "error");
  timers[area] = setTimeout(() => set(area), success ? 20000 : 60000);
}

function subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; }
function getSnapshot() { return snapshot; }
export function useActivity(): Snapshot { return useSyncExternalStore(subscribe, getSnapshot, getSnapshot); }
