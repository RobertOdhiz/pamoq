"use client";

import { ChevronDown, MessageSquare, Minus, PanelLeft, X } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

export function DashboardAskLayout({ composer, results, resultVersion, hasResults }: {
  composer: ReactNode; results: ReactNode; resultVersion: number; hasResults: boolean;
}) {
  const anchor = useRef<HTMLDivElement>(null);
  const composerPanel = useRef<HTMLDivElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const answerToggle = useRef<HTMLButtonElement>(null);
  const [inlineHeight, setInlineHeight] = useState(0);
  const [docked, setDocked] = useState(false);
  const [minimized, setMinimized] = useState(false);
  const [closedAt, setClosedAt] = useState<number | null>(0);
  const dialogId = useId();
  const resultsId = useId();
  const reduceMotion = useReducedMotion();
  const showResults = !docked || (hasResults && !minimized && closedAt !== resultVersion);
  const transition = { duration: reduceMotion ? 0 : 0.24, ease: "easeOut" as const };

  useEffect(() => {
    const zone = anchor.current;
    if (!zone) return;
    let frame = 0;
    const updatePosition = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        setDocked(zone.getBoundingClientRect().bottom <= 0);
      });
    };
    // A scroll jump can move the marker from below the viewport to above it in one frame.
    window.addEventListener("scroll", updatePosition, { passive: true });
    window.addEventListener("resize", updatePosition);
    updatePosition();
    return () => {
      window.removeEventListener("scroll", updatePosition);
      window.removeEventListener("resize", updatePosition);
      cancelAnimationFrame(frame);
    };
  }, [inlineHeight]);

  useEffect(() => {
    const panel = composerPanel.current;
    if (!panel || docked) return;
    const observer = new ResizeObserver(() => setInlineHeight(panel.offsetHeight));
    observer.observe(panel);
    return () => observer.disconnect();
  }, [docked]);

  function minimize() {
    setMinimized(true);
    requestAnimationFrame(() => launcher.current?.focus({ preventScroll: true }));
  }

  function closeResults() {
    setClosedAt(resultVersion);
    answerToggle.current?.focus({ preventScroll: true });
  }

  return (
    <div className="relative [overflow-anchor:none]">
      <div ref={anchor} aria-hidden className="pointer-events-none absolute h-px w-px" style={{ top: inlineHeight }} />
      {docked && <div aria-hidden style={{ height: inlineHeight }} />}
      <motion.section layoutRoot={docked} aria-label="Ask a question" data-docked={docked}
        className={docked
          ? "pointer-events-none fixed inset-x-3 bottom-3 z-30 flex flex-col-reverse items-end gap-2 sm:inset-x-5 sm:bottom-5 lg:flex-row-reverse lg:items-end"
          : "flex min-w-0 flex-col gap-4"}
        onKeyDown={(event) => {
          if (docked && !minimized && event.key === "Escape" && !event.defaultPrevented) {
            event.preventDefault();
            minimize();
          }
        }}>
        <motion.div ref={composerPanel} layout={reduceMotion ? false : "position"} transition={transition}
          role={docked && !minimized ? "dialog" : undefined} aria-label={docked && !minimized ? "Ask a question" : undefined}
          className={docked
            ? `pointer-events-auto min-w-0 rounded-2xl border border-line bg-surface shadow-xl ${minimized ? "" : "w-full max-w-md"}`
            : "min-w-0"}>
          {docked && minimized && (
            <button ref={launcher} type="button" aria-expanded={false} aria-controls={dialogId}
              onClick={() => {
                setMinimized(false);
                requestAnimationFrame(() => composerPanel.current?.querySelector<HTMLElement>("input:not(:disabled), textarea:not(:disabled), button")?.focus({ preventScroll: true }));
              }}
              className="flex items-center gap-2 rounded-2xl bg-accent px-4 py-3 text-sm font-semibold text-white hover:opacity-90">
              <MessageSquare className="size-4" aria-hidden /> Ask a question
            </button>
          )}
          <div id={dialogId} hidden={docked && minimized}>
            {docked && (
              <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-2">
                <h2 className="text-sm font-semibold">Ask a question</h2>
                <div className="flex items-center gap-1">
                  {hasResults && <button ref={answerToggle} type="button" aria-controls={resultsId} aria-expanded={showResults}
                    onClick={() => setClosedAt(showResults ? resultVersion : null)}
                    className="flex min-h-8 items-center gap-1 rounded-lg px-2 text-xs font-medium text-muted hover:bg-background hover:text-foreground">
                    <PanelLeft className="size-4" aria-hidden /> Answers
                  </button>}
                  <button type="button" onClick={minimize} aria-label="Minimize ask panel"
                    className="grid size-8 place-items-center rounded-lg text-muted hover:bg-background hover:text-foreground">
                    <Minus className="size-4" aria-hidden />
                  </button>
                </div>
              </header>
            )}
            <div className={docked ? "max-h-[min(52dvh,27rem)] overflow-auto overscroll-contain p-3" : undefined}>
              {composer}
            </div>
          </div>
        </motion.div>
        <motion.div layout={reduceMotion ? false : "position"} transition={transition} initial={false} id={resultsId}
          animate={{ opacity: showResults ? 1 : 0, x: docked && !showResults && !reduceMotion ? 12 : 0 }}
          inert={!showResults} aria-hidden={!showResults}
          className={docked
            ? `min-w-0 w-full rounded-2xl border border-line bg-surface shadow-xl sm:max-w-md lg:max-w-[min(36rem,calc(100vw-31rem))] ${showResults ? "pointer-events-auto" : "pointer-events-none"}`
            : "flex min-w-0 flex-col"}>
          {docked && showResults && (
            <header className="flex items-center justify-between border-b border-line px-4 py-2">
              <h2 className="text-sm font-semibold">Answers</h2>
              <button type="button" aria-label="Hide answers" onClick={closeResults}
                className="grid size-8 place-items-center rounded-lg text-muted hover:bg-background hover:text-foreground">
                <X className="hidden size-4 lg:block" aria-hidden />
                <ChevronDown className="size-4 lg:hidden" aria-hidden />
              </button>
            </header>
          )}
          <div className={docked ? "max-h-[32dvh] overflow-auto overscroll-contain p-3 lg:max-h-[min(72dvh,44rem)]" : undefined}>
            {results}
          </div>
        </motion.div>
      </motion.section>
    </div>
  );
}
