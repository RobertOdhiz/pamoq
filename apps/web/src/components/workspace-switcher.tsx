"use client";

import { Building2, Check, ChevronsUpDown } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { Spinner } from "@/components/ui";
import type { WorkspaceChoice } from "@/lib/api";

export function WorkspaceSwitcher({ active, workspaces, switching, onSwitch }: {
  active: WorkspaceChoice;
  workspaces: WorkspaceChoice[];
  switching: boolean;
  onSwitch: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLButtonElement>('[aria-checked="true"]')?.focus();
    function closeOutside(event: PointerEvent | FocusEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    }
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("focusin", closeOutside);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("focusin", closeOutside);
    };
  }, [open]);

  function close() {
    setOpen(false);
    trigger.current?.focus();
  }

  function onMenuKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape" || event.key === "Tab") {
      if (event.key === "Escape") event.preventDefault();
      close();
      return;
    }
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    const options = Array.from(menu.current?.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]') ?? []);
    if (!options.length) return;
    event.preventDefault();
    const index = options.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === "Home") options[0].focus();
    else if (event.key === "End") options.at(-1)?.focus();
    else options[(index + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length].focus();
  }

  return (
    <div ref={root} className="relative min-w-0 flex-1 sm:flex-none">
      <button ref={trigger} type="button" aria-label={`Switch workspace, current workspace ${active.name}`}
        aria-haspopup="menu" aria-expanded={open} aria-controls={open ? id : undefined}
        aria-busy={switching} disabled={switching}
        onClick={() => setOpen((value) => !value)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            setOpen(true);
          }
        }}
        className="group flex h-10 w-full min-w-0 items-center gap-2 rounded-lg border border-line bg-surface px-2 text-left transition hover:border-accent/40 hover:bg-background/70 sm:w-52 sm:px-2.5 lg:w-48 xl:w-56">
        <span className="hidden size-6 shrink-0 items-center justify-center rounded-md bg-accent/10 text-accent sm:flex">
          <Building2 className="size-3.5" aria-hidden />
        </span>
        <span className="min-w-0 flex-1 truncate text-xs font-semibold sm:text-sm">{active.name}</span>
        {switching ? <Spinner className="shrink-0 text-muted" /> :
          <ChevronsUpDown className="size-4 shrink-0 text-muted group-hover:text-foreground" aria-hidden />}
      </button>
      {open && (
        <div ref={menu} id={id} role="menu" aria-label="Switch workspace" onKeyDown={onMenuKey}
          className="absolute left-0 top-full z-50 mt-2 w-[min(18rem,calc(100vw-6.5rem))] overflow-hidden rounded-xl border border-line bg-surface shadow-lg sm:w-72">
          <p aria-hidden className="border-b border-line px-3 py-2 text-xs font-medium text-muted">Workspaces</p>
          <div className="max-h-[min(22rem,55vh)] overflow-y-auto overscroll-contain p-1.5">
            {workspaces.map((workspace) => {
              const selected = active.id === workspace.id;
              return (
                <button key={workspace.id} type="button" role="menuitemradio" aria-checked={selected} tabIndex={-1}
                  onClick={() => {
                    close();
                    if (!selected) onSwitch(workspace.id);
                  }}
                  className={`flex w-full min-w-0 items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-background focus-visible:bg-background focus-visible:outline-offset-[-2px] ${selected ? "bg-accent/5" : ""}`}>
                  <span className={`flex size-8 shrink-0 items-center justify-center rounded-lg ${selected ? "bg-accent/10 text-accent" : "bg-background text-muted"}`}>
                    <Building2 className="size-4" aria-hidden />
                  </span>
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-sm font-medium">{workspace.name}</span>
                    <span className="text-xs text-muted">{workspace.role === "owner" ? "Owner" : "Member"}</span>
                  </span>
                  {selected && <Check className="size-4 shrink-0 text-accent" aria-hidden />}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
