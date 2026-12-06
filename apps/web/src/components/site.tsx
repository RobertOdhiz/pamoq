import Link from "next/link";
import { CookieSettingsButton } from "@/components/cookie-consent";
import { Logo } from "@/components/ui";
import { COPYRIGHT_YEAR } from "@/lib/legal";

export { SiteHeader } from "@/components/site-header";

export function SiteFooter() {
  const col = "flex flex-col gap-2 text-sm";
  const link = "text-muted hover:text-foreground";
  return (
    <footer className="border-t border-line bg-surface">
      <div className="mx-auto grid w-full max-w-6xl gap-10 px-4 py-12 sm:grid-cols-2 sm:px-8 lg:grid-cols-4">
        <div className="flex flex-col gap-3">
          <Logo />
          <p className="max-w-xs text-sm text-muted">Dashboards and plain-language answers from the data you already have.</p>
        </div>
        <div className={col}>
          <span className="font-medium">Product</span>
          <Link href="/app" className={link}>Your workspace</Link>
          <Link href="/signup" className={link}>Create an account</Link>
          <Link href="/docs" className={link}>Help and guides</Link>
          <Link href="/status" className={link}>System status</Link>
        </div>
        <div className={col}>
          <span className="font-medium">Legal</span>
          <Link href="/privacy" className={link}>Privacy policy</Link>
          <Link href="/terms" className={link}>Terms of use</Link>
          <Link href="/cookies" className={link}>Cookie policy</Link>
          <CookieSettingsButton className={`text-left ${link}`} />
        </div>
        <div className={col}>
          <span className="font-medium">Your data</span>
          <span className="text-muted">Encrypted, never sold, deletable any time.</span>
          <Link href="/privacy#your-rights" className={link}>Your rights</Link>
        </div>
      </div>
      <div className="border-t border-line">
        <p className="mx-auto w-full max-w-6xl px-4 py-5 text-xs text-muted sm:px-8">© {COPYRIGHT_YEAR} pamoq. All rights reserved.</p>
      </div>
    </footer>
  );
}
