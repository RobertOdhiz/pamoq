import Link from "next/link";
import { ButtonLink, Logo } from "@/components/ui";

const STEPS = [
  { n: "1", title: "Add your data", body: "Drop in a spreadsheet, or connect a tool you already use." },
  { n: "2", title: "Get a dashboard", body: "pamoq looks at your columns and builds charts for you." },
  { n: "3", title: "Ask questions", body: "Type a question in plain language and get an answer." },
];

export default function Home() {
  return (
    <div className="flex flex-1 flex-col">
      <nav className="mx-auto flex w-full max-w-5xl items-center justify-between px-4 py-5 sm:px-8">
        <Logo />
        <div className="flex items-center gap-2">
          <ButtonLink href="/login" variant="ghost">Sign in</ButtonLink>
          <ButtonLink href="/signup">Get started</ButtonLink>
        </div>
      </nav>

      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-16 px-4 py-12 sm:px-8 sm:py-20">
        <header className="flex max-w-2xl flex-col gap-5">
          <h1 className="text-4xl font-semibold leading-tight tracking-tight sm:text-5xl">
            Understand your data without writing a line of code.
          </h1>
          <p className="text-lg text-muted">
            Upload a file or connect your tools. pamoq builds the dashboard and answers your
            questions in plain language.
          </p>
          <div>
            <ButtonLink href="/signup" className="px-6 py-3 text-base">Try it with your own file</ButtonLink>
          </div>
        </header>

        <ol className="grid gap-4 sm:grid-cols-3">
          {STEPS.map((s) => (
            <li key={s.n} className="rounded-xl border border-line bg-surface p-5">
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-accent/10 text-sm font-semibold text-accent">
                {s.n}
              </span>
              <p className="mt-4 font-medium">{s.title}</p>
              <p className="mt-1 text-sm text-muted">{s.body}</p>
            </li>
          ))}
        </ol>
      </main>

      <footer className="mx-auto w-full max-w-5xl px-4 py-6 text-sm text-muted sm:px-8">
        <Link href="/status" className="hover:text-foreground">System status</Link>
      </footer>
    </div>
  );
}
