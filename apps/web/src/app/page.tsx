import { OnboardingVisit } from "@/components/onboarding-visit";
import Image from "next/image";
import Link from "next/link";
import { ArrowRight, ChartNoAxesCombined, Database, FileSpreadsheet, Link2, MessageSquareText, Upload } from "lucide-react";
import { SiteFooter, SiteHeader } from "@/components/site";
import { ButtonLink } from "@/components/ui";
import { SHOTS } from "@/lib/docs";

const sources = [
  { label: "CSV & Excel", href: "/docs/upload", icon: Upload },
  { label: "Google Sheets", href: "/docs/google-sheets", icon: FileSpreadsheet },
  { label: "APIs & links", href: "/docs/apis", icon: Link2 },
  { label: "Databases", href: "/docs/databases", icon: Database },
];

const workflow = [
  { title: "Start with the data you have", body: "Upload a file or connect a live source. Review the changes pamoq suggests before saving an upload.", icon: Upload },
  { title: "See the numbers that matter", body: "Start with charts based on your columns. Then adjust the layout and charts to suit your team.", icon: ChartNoAxesCombined },
  { title: "Ask the next question", body: "Type a question in plain language. See the answer, how it was calculated, and the rows behind it.", icon: MessageSquareText },
];

export default function Home() {
  const dashboard = SHOTS.dashboard;

  return (
    <>
      <SiteHeader />
      <OnboardingVisit />
      <main id="main" tabIndex={-1} className="flex-1 outline-none">
        <section className="home-hero">
          <div className="relative mx-auto grid max-w-7xl items-center gap-10 px-4 py-14 sm:px-8 sm:py-20 lg:grid-cols-[1fr_1.08fr] lg:gap-6 lg:py-28">
            <div className="relative z-10 max-w-xl">
              <p className="mb-5 text-sm font-semibold text-indigo-300">Data analytics for teams</p>
              <h1 className="text-5xl font-semibold leading-[1.02] tracking-[-0.065em] text-white sm:text-6xl xl:text-7xl">
                Turn your data into <span className="home-highlight">clear answers.</span>
              </h1>
              <p className="mt-6 max-w-lg text-lg leading-relaxed text-slate-300">
                Connect the tools you already use, build dashboards, and ask questions in plain language. All in one shared workspace.
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-3">
                <Link href="/signup" className="inline-flex min-h-12 items-center gap-2 rounded-xl bg-[#a79dff] px-5 font-semibold text-[#17112f] hover:bg-[#c4bbff]">Get started free <ArrowRight className="size-4" aria-hidden /></Link>
                <Link href="/demo" className="inline-flex min-h-12 items-center rounded-xl border border-white/20 px-4 text-sm font-medium text-white hover:bg-white/10 sm:px-5 sm:text-base">Explore a demo</Link>
              </div>
            </div>
            <figure className="home-scene">
              <div className="home-platform" aria-hidden />
              <div className="home-screen">
                <Image src={dashboard.src} width={dashboard.width} height={dashboard.height} preload
                  alt="pamoq dashboard for sample Kenya branch sales" sizes="(min-width: 1280px) 590px, (min-width: 1024px) 48vw, 92vw" />
              </div>
              <div className="home-answer" aria-hidden>
                <MessageSquareText className="size-5 shrink-0 text-indigo-300" />
                <div>
                  <div className="text-[10px] font-medium uppercase tracking-wider text-indigo-200 sm:text-xs">Ask your data</div>
                  <div className="mt-1 text-xs font-semibold text-white sm:text-sm">Which branch sold the most?</div>
                </div>
              </div>
              <figcaption className="sr-only">Sample dashboard with the question “Which branch sold the most?”</figcaption>
            </figure>
          </div>
          <div className="relative border-t border-white/15">
            <nav aria-label="Supported data sources" className="mx-auto grid max-w-7xl grid-cols-2 gap-x-3 gap-y-2 px-4 py-5 sm:flex sm:flex-wrap sm:items-center sm:justify-between sm:px-8">
              {sources.map(({ label, href, icon: Icon }) => (
                <Link key={href} href={href} className="flex min-h-10 items-center gap-2.5 rounded-md px-2 text-sm font-medium text-slate-200 hover:bg-white/10 hover:text-white">
                  <Icon className="size-4 text-indigo-300" aria-hidden />{label}
                </Link>
              ))}
            </nav>
          </div>
        </section>
        <section className="mx-auto w-full max-w-7xl px-4 py-14 sm:px-8 sm:py-20">
          <h2 className="max-w-2xl text-3xl font-semibold tracking-tight sm:text-5xl">From source to dashboard</h2>
          <ul className="mt-8 grid gap-4 md:grid-cols-3">
            {workflow.map(({ title, body, icon: Icon }) => (
              <li key={title} className="rounded-2xl border border-line bg-surface p-6">
                <Icon className="mb-5 size-6 text-accent" aria-hidden />
                <h3 className="text-lg font-semibold">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted">{body}</p>
              </li>
            ))}
          </ul>
          <div className="mt-12 flex flex-wrap items-center justify-between gap-5 rounded-2xl border border-line bg-surface p-6 sm:p-8">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight">Build your first dashboard</h2>
              <p className="mt-1 text-muted">Bring your own data or use the sample dataset in the workspace.</p>
            </div>
            <ButtonLink href="/signup" className="min-h-11 px-5">Create an account <ArrowRight className="size-4" aria-hidden /></ButtonLink>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
