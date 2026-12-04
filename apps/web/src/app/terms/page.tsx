import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage } from "@/components/legal-page";
import { COMPANY, TERMS_VERSION } from "@/lib/legal";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("Terms of use", "The rules for using pamoq: your account, your data, acceptable use, and our responsibilities.");

export default function TermsPage() {
  return (
    <LegalPage
      title="Terms of use"
      version={TERMS_VERSION}
      intro={<p>These terms are the agreement between you and {COMPANY.name} for using pamoq. By creating an account, you accept them. Please read them together with our <Link href="/privacy">Privacy policy</Link>.</p>}
      sections={[
        {
          id: "accounts", title: "Your account",
          body: <ul>
            <li>You must be at least 18 and able to enter a contract. If you sign up for an organisation, you confirm you may accept these terms on its behalf.</li>
            <li>Give accurate details and keep your password private. You are responsible for what happens under your account; tell us straight away at {COMPANY.privacyEmail} if you suspect misuse.</li>
          </ul>,
        },
        {
          id: "your-data", title: "Your data",
          body: <>
            <p><strong>You own your data.</strong> You give us permission to store and process it only to provide pamoq to you: building dashboards, answering questions and syncing your connections.</p>
            <p>If your data includes other people&apos;s personal data, you are responsible for having a lawful basis to share it with us, and we process it as your data processor. A data processing agreement is available on request.</p>
            <p>You can export or delete your data at any time from Settings.</p>
          </>,
        },
        {
          id: "acceptable-use", title: "Acceptable use",
          body: <>
            <p>Do not use pamoq to:</p>
            <ul>
              <li>break any law, or store or process data you have no right to use;</li>
              <li>try to access other workspaces, test or bypass our security, or probe internal systems;</li>
              <li>overload the service, scrape it, or resell it without our written agreement;</li>
              <li>upload malware, or content that infringes others&apos; rights.</li>
            </ul>
            <p>We may suspend accounts that break these rules, and we will tell you why unless the law prevents it.</p>
          </>,
        },
        {
          id: "connections", title: "Connected tools",
          body: <p>When you connect a tool (for example Google Sheets), you authorise pamoq to read data from it with the access you provide. Your use of that tool stays subject to its own terms. You can remove a connection, and the data pamoq synced from it, at any time.</p>,
        },
        {
          id: "ai", title: "AI-generated answers",
          body: <p>Answers to questions are produced automatically and can be wrong. pamoq always shows how an answer was calculated. Check important figures before relying on them for financial, legal or other significant decisions.</p>,
        },
        {
          id: "availability", title: "Availability and changes",
          body: <p>We work to keep pamoq available and secure, but provide it &ldquo;as is&rdquo; without a guaranteed uptime unless we agree one in writing. We may change or improve features; if a change significantly reduces what you can do, we will tell you in advance.</p>,
        },
        {
          id: "fees", title: "Fees",
          body: <p>pamoq is currently free to use. We will give you at least 30 days&apos; notice before introducing charges, and you will never be charged without agreeing to it.</p>,
        },
        {
          id: "ending", title: "Ending your use",
          body: <p>You can stop using pamoq and delete your account at any time. We may end or suspend your access if you seriously or repeatedly break these terms. When an account is deleted, its data is deleted as described in the Privacy policy.</p>,
        },
        {
          id: "liability", title: "Liability",
          body: <p>Nothing in these terms limits liability that cannot be limited by law. Otherwise, to the extent the law allows, we are not liable for indirect or consequential losses, and our total liability is limited to [the amount you paid us in the 12 months before the claim].</p>,
        },
        {
          id: "law", title: "Governing law",
          body: <p>These terms are governed by the laws of {COMPANY.country}. This does not take away any protection you have under the consumer or data-protection laws of the country where you live.</p>,
        },
        {
          id: "updates", title: "Updates to these terms",
          body: <p>When these terms change materially, we update the version and date, notify you, and ask you to accept the new version before you continue.</p>,
        },
      ]}
    />
  );
}
