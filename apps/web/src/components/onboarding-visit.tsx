"use client";

import { useEffect } from "react";
import { CONSENT_CHANGED, trackOnboarding } from "@/lib/onboarding";

export function OnboardingVisit({ demo = false }: { demo?: boolean }) {
  useEffect(() => {
    const question = demo ? document.querySelector<HTMLDetailsElement>("#demo-question") : null;
    const recordVisit = () => {
      trackOnboarding(demo ? "demo_opened" : "visit");
      if (question?.open) trackOnboarding("demo_answer");
    };
    recordVisit();
    window.addEventListener(CONSENT_CHANGED, recordVisit);
    question?.addEventListener("toggle", recordVisit);
    return () => {
      window.removeEventListener(CONSENT_CHANGED, recordVisit);
      question?.removeEventListener("toggle", recordVisit);
    };
  }, [demo]);

  return null;
}
