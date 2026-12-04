"use client";

import { Eye, EyeOff } from "lucide-react";
import { useId, useState, type ComponentProps, type KeyboardEvent } from "react";

// Password input with show/hide and a Caps Lock warning.
export function PasswordField({ label, hint, ...props }: ComponentProps<"input"> & { label: string; hint?: string }) {
  const [visible, setVisible] = useState(false);
  const [caps, setCaps] = useState(false);
  const id = useId();
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => setCaps(e.getModifierState?.("CapsLock") ?? false);

  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor={id} className="font-medium">{label}</label>
      <div className="relative">
        <input id={id} type={visible ? "text" : "password"} onKeyUp={onKey} onKeyDown={onKey}
          spellCheck={false} autoCapitalize="none" aria-describedby={hint ? `${id}-hint` : undefined}
          className="w-full rounded-lg border border-line bg-surface py-2.5 pl-3 pr-11 text-base outline-none transition focus:border-accent focus:ring-2 focus:ring-accent/20"
          {...props} />
        <button type="button" onClick={() => setVisible(!visible)} aria-label={visible ? "Hide password" : "Show password"}
          aria-controls={id} className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-muted hover:text-foreground">
          {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      </div>
      {caps && <span className="text-warn">Caps Lock is on.</span>}
      {hint && <span id={`${id}-hint`} className="text-muted">{hint}</span>}
    </div>
  );
}
