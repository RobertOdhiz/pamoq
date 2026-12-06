import { OnboardingVisit } from "@/components/onboarding-visit";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Metadata } from "next";
import { ArrowDown, BarChart3, MessageSquareText } from "lucide-react";
import { DemoDataButton } from "@/components/session-cta";
import { SiteFooter, SiteHeader } from "@/components/site";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("demo");

const sampleUrl = "/samples/kenya-branch-sales.csv";
const number = new Intl.NumberFormat("en-KE");
const monthName = new Intl.DateTimeFormat("en-KE", { month: "short", timeZone: "UTC" });

function sampleSales() {
  const [, ...rows] = readFileSync(join(process.cwd(), "public", sampleUrl), "utf8").trim().split(/\r?\n/);
  const branches = new Map<string, number>();
  const months = new Map<string, number>();
  let sales = 0;
  let units = 0;

  // The bundled sample has six unquoted fields and whole-shilling amounts.
  for (const row of rows) {
    const [date, branch, , , quantity, amount] = row.split(",");
    const month = date.slice(0, 7);
    const value = Number(amount);
    sales += value;
    units += Number(quantity);
    branches.set(branch, (branches.get(branch) ?? 0) + value);
    months.set(month, (months.get(month) ?? 0) + value);
  }

  return {
    count: rows.length,
    sales,
    units,
    branches: [...branches].sort((a, b) => b[1] - a[1]),
    months: [...months].sort(([a], [b]) => a.localeCompare(b)),
  };
}

export default function DemoPage() {
  const { count, sales, units, branches, months } = sampleSales();
  const [winner, highestSales] = branches[0];
  const peakMonth = Math.max(...months.map(([, total]) => total));
  const metrics = [
    ["Total sales", `KSh ${number.format(sales)}`],
    ["Transactions", number.format(count)],
    ["Units sold", number.format(units)],
  ];

  return (
    <>
      <SiteHeader />
      <OnboardingVisit demo />
      <main id="main" tabIndex={-1} className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 outline-none sm:px-8 sm:py-16">
        <header className="flex flex-wrap items-end justify-between gap-5 border-b border-line pb-7">
          <div>
            <p className="mb-2 flex items-center gap-2 text-sm font-semibold text-accent"><BarChart3 className="size-4" aria-hidden /> Sample dashboard</p>
            <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">Kenya Branch Sales</h1>
            <p className="mt-3 max-w-xl text-muted">Explore a year of fictional sales across {branches.length} branches and see how pamoq answers a question about the data.</p>
          </div>
          <DemoDataButton />
        </header>

        <div className="mt-7 grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <section aria-labelledby="overview-title" className="flex min-w-0 flex-col gap-4">
            <h2 id="overview-title" className="text-xl font-semibold">Sales overview</h2>
            <dl className="grid gap-2 sm:grid-cols-3 lg:gap-3">
              {metrics.map(([label, value]) => (
                <div key={label} className="rounded-xl border border-line bg-surface p-3">
                  <dt className="text-sm text-muted">{label}</dt>
                  <dd className="mt-1 font-semibold tabular-nums">{value}</dd>
                </div>
              ))}
            </dl>
            <figure className="rounded-xl border border-line bg-surface p-4">
              <figcaption className="font-semibold">Monthly sales</figcaption>
              <ol className="mt-4 grid grid-cols-6 gap-2 sm:grid-cols-12">
                {months.map(([month, total]) => {
                  const label = monthName.format(new Date(`${month}-01T00:00:00Z`));
                  return (
                    <li key={month} title={`${label} · KSh ${number.format(total)}`} className="flex min-w-0 flex-col items-center gap-2">
                      <span className="sr-only">{number.format(total)} Kenyan shillings in </span>
                      <span aria-hidden className="flex h-24 w-full max-w-9 items-end rounded-t bg-accent/5">
                        <span className="w-full rounded-t bg-accent/65" style={{ height: `${total / peakMonth * 100}%` }} />
                      </span>
                      <span className="text-xs text-muted">{label}</span>
                    </li>
                  );
                })}
              </ol>
            </figure>
            <a href={sampleUrl} download className="self-start text-sm font-medium text-accent underline underline-offset-4">Download the sample CSV</a>
          </section>

          <section aria-labelledby="question-title" className="flex min-w-0 flex-col gap-4">
            <h2 id="question-title" className="text-xl font-semibold">Ask a question</h2>
            <details id="demo-question" className="group rounded-xl border border-accent/35 bg-surface">
              <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 rounded-xl bg-accent/5 px-4 py-3 font-semibold hover:bg-accent/10 [&::-webkit-details-marker]:hidden">
                <MessageSquareText className="size-5 shrink-0 text-accent" aria-hidden />
                <span>Which branch sold the most?</span>
                <ArrowDown className="ml-auto size-4 shrink-0 text-accent transition-transform group-open:rotate-180" aria-hidden />
              </summary>
              <div className="space-y-5 border-t border-line p-4 sm:p-5">
                <p className="text-lg"><strong>{winner}</strong> had the highest sales at <strong>KSh {number.format(highestSales)}</strong>.</p>
                <figure>
                  <figcaption className="mb-3 text-sm font-semibold">Sales by branch</figcaption>
                  <ol className="space-y-3">
                    {branches.map(([branch, total], index) => (
                      <li key={branch}>
                        <div className="mb-1 flex justify-between gap-2 text-sm">
                          <span>{branch}</span><span className="shrink-0 tabular-nums">KSh {number.format(total)}</span>
                        </div>
                        <div className="h-2 rounded-full bg-accent/10" aria-hidden>
                          <div className={`h-full rounded-full ${index === 0 ? "bg-accent" : "bg-accent/45"}`} style={{ width: `${total / highestSales * 100}%` }} />
                        </div>
                      </li>
                    ))}
                  </ol>
                </figure>
                <div className="rounded-lg bg-background p-3 text-sm text-muted">
                  <h3 className="mb-1 font-semibold text-foreground">How it was calculated</h3>
                  <p>Group all {number.format(count)} transactions by branch, add up the sales in Kenyan shillings for each branch, and rank the totals from highest to lowest.</p>
                </div>
                <DemoDataButton />
              </div>
            </details>
          </section>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
