import { ChartNoAxesCombined, MessageSquareText, Upload } from "lucide-react";
import { SiteFooter, SiteHeader } from "@/components/site";
import { ButtonLink } from "@/components/ui";

const steps = [
  { title: "Add your data", body: "Upload a spreadsheet or connect a tool you already use.", icon: Upload },
  { title: "Get a dashboard", body: "pamoq reads your columns and creates charts you can share with your team.", icon: ChartNoAxesCombined },
  { title: "Ask questions", body: "Get answers in plain language and see the data behind them.", icon: MessageSquareText },
];

export default function Home() {
  return (
    <>
      <SiteHeader />
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-14 sm:px-8 sm:py-24">
        <div className="max-w-3xl">
          <h1 className="text-4xl font-semibold leading-tight tracking-tight sm:text-6xl">
            Understand your data without writing a line of code.
          </h1>
          <p className="mt-5 max-w-xl text-lg text-muted">
            Connect your tools, build dashboards, and ask questions about your data in a shared workspace.
          </p>
          <ButtonLink href="/signup" className="mt-7 px-5 py-3">Get started</ButtonLink>
        </div>
        <ul className="mt-14 grid gap-4 sm:mt-20 sm:grid-cols-3">
          {steps.map(({ title, body, icon: Icon }) => (
            <li key={title} className="rounded-2xl border border-line bg-surface p-5">
              <Icon className="mb-4 h-5 w-5 text-accent" aria-hidden />
              <h2 className="font-semibold">{title}</h2>
              <p className="mt-1 text-sm text-muted">{body}</p>
            </li>
          ))}
        </ul>
      </main>
      <SiteFooter />
    </>
  );
}
