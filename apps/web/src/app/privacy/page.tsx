import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage } from "@/components/legal-page";
import { COMPANY, DATA_REGION, PRIVACY_VERSION } from "@/lib/legal";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("privacy");

export default function PrivacyPage() {
  return (
    <LegalPage
      title="Privacy policy"
      version={PRIVACY_VERSION}
      intro={<p>Your data is yours. This policy explains what pamoq collects, why, where it is kept, who can see it, and how you stay in control. It is written to meet the Kenya Data Protection Act (2019), Nigeria Data Protection Act (2023), South Africa&apos;s POPIA, and the EU/UK GDPR.</p>}
      sections={[
        {
          id: "who-we-are", title: "Who we are",
          body: <>
            <p>pamoq is operated by {COMPANY.name}, {COMPANY.address}, registered in {COMPANY.country} (&ldquo;we&rdquo;).</p>
            <p>For your <strong>account details</strong> we are the data controller. For the <strong>data you upload or connect</strong> (spreadsheets, synced tables) we act as your data processor: we only process it to provide pamoq to you, on your instructions.</p>
          </>,
        },
        {
          id: "what-we-collect", title: "What we collect",
          body: <ul>
            <li><strong>Account:</strong> your name, email address, a one-way hash of your password (never the password itself), your country, and your workspace name.</li>
            <li><strong>Consent records:</strong> which version of our Terms and this policy you accepted, and when.</li>
            <li><strong>Your workspace data:</strong> files you upload, data synced from tools you connect, questions you ask and the answers produced.</li>
            <li><strong>Connection credentials:</strong> API keys and Google service-account keys you add. These are encrypted at rest and never shown again, not even to you.</li>
            <li><strong>Security information:</strong> your IP address is used briefly to limit repeated sign-in attempts, and we count failed sign-ins to protect your account.</li>
          </ul>,
        },
        {
          id: "what-we-dont", title: "What we don't do",
          body: <ul>
            <li>We do not sell or rent your data, or share it for advertising.</li>
            <li>We do not use advertising or cross-site tracking cookies.</li>
            <li>We do not use your workspace data to train AI models.</li>
          </ul>,
        },
        {
          id: "how-we-use", title: "How we use it, and our legal basis",
          body: <>
            <ul>
              <li><strong>To provide pamoq</strong>: building dashboards, answering questions, keeping connections in sync (performance of our contract with you).</li>
              <li><strong>To keep pamoq secure</strong>: rate limits, lockouts after failed sign-ins, and abuse prevention (our legitimate interest in protecting you and the service).</li>
              <li><strong>To meet legal obligations</strong>, such as responding to lawful requests.</li>
              <li><strong>Optional product analytics</strong>, only if you switch them on in Cookie settings (your consent). We record onboarding steps and elapsed time. The events contain no account identifiers, dataset names, questions, or answers.</li>
            </ul>
            <p><strong>AI answers.</strong> When you ask a question, the AI model receives your question, the names and types of the columns in that dataset, and a few example values. To phrase the one-sentence answer it also receives the first rows of the query result. Your workspace operator chooses the model. It can run entirely on pamoq&apos;s own servers, and sending results to the model can be switched off.</p>
          </>,
        },
        {
          id: "where-stored", title: "Where your data is stored",
          body: <>
            <p>Your account and workspace data are stored in {DATA_REGION}. Each workspace has its own isolated storage area that other workspaces cannot read.</p>
            <p>We only transfer personal data across borders where the law allows it: to a country with adequate protection, or with appropriate safeguards such as contractual clauses, as required by section 48 of the Kenya Data Protection Act, Part VIII of the Nigeria Data Protection Act, section 72 of POPIA and Chapter V of the GDPR.</p>
          </>,
        },
        {
          id: "retention", title: "How long we keep it",
          body: <ul>
            <li>Account and workspace data: until you delete it, or delete your account.</li>
            <li>When you delete a dataset, connection or your account, it is removed from our live systems immediately and from backups within [30] days.</li>
            <li>Sign-in rate-limit data: minutes. Failed sign-in counters reset when you sign in successfully.</li>
          </ul>,
        },
        {
          id: "security", title: "How we protect it",
          body: <ul>
            <li>Passwords are hashed with Argon2. Keys and credentials are encrypted at rest.</li>
            <li>Every workspace&apos;s data sits in a separate area with its own read-only database account; queries, including AI-written ones, can only read that area.</li>
            <li>Traffic is encrypted in transit (HTTPS). Sessions use secure, HTTP-only cookies.</li>
            <li>If a breach affecting your personal data occurs, we will notify you and the relevant regulator within the time limits the law sets (for example, 72 hours under the Kenya Data Protection Act and the GDPR).</li>
          </ul>,
        },
        {
          id: "your-rights", title: "Your rights",
          body: <>
            <p>You can, at any time:</p>
            <ul>
              <li><strong>See and download</strong> what we hold about you (Settings → Privacy &amp; data → Export).</li>
              <li><strong>Correct</strong> your details, <strong>delete</strong> your account and all its data (Settings → Privacy &amp; data).</li>
              <li><strong>Object</strong> to or <strong>restrict</strong> processing, and <strong>withdraw consent</strong> for anything based on consent.</li>
              <li><strong>Complain</strong> to a regulator: the Office of the Data Protection Commissioner (Kenya), the Nigeria Data Protection Commission, the Information Regulator (South Africa), or your local authority.</li>
            </ul>
            <p>For anything you can&apos;t do in the app, email {COMPANY.privacyEmail}. We reply within 30 days.</p>
          </>,
        },
        {
          id: "children", title: "Children",
          body: <p>pamoq is for businesses and is not intended for anyone under 18. We do not knowingly collect children&apos;s personal data.</p>,
        },
        {
          id: "changes", title: "Changes to this policy",
          body: <p>When we change this policy materially, we update its version and date, tell you in the app or by email, and ask you to review it. See also our <Link href="/terms">Terms of use</Link> and <Link href="/cookies">Cookie policy</Link>.</p>,
        },
      ]}
    />
  );
}
