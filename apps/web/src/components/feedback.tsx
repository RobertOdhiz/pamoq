"use client";

import { Check } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";

// Short, animated confirmation next to the control that caused it ("Saved", "Copied", "Pinned")
export function Feedback({ show, children, tone = "ok" }: { show: boolean; children: React.ReactNode; tone?: "ok" | "muted" }) {
  return (
    <AnimatePresence>
      {show && (
        <motion.span role="status" initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          className={`inline-flex items-center gap-1.5 text-sm font-medium ${tone === "ok" ? "text-ok" : "text-muted"}`}>
          <motion.span initial={{ scale: 0.4 }} animate={{ scale: 1 }} transition={{ type: "spring", stiffness: 500, damping: 18 }}
            className="inline-flex"><Check className="h-4 w-4" aria-hidden /></motion.span>
          {children}
        </motion.span>
      )}
    </AnimatePresence>
  );
}
