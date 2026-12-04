import Link from "next/link";

export function TermsCheckbox({ accepted, onChange }: {
  accepted: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-3 text-sm">
      <input type="checkbox" required checked={accepted} onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--accent)]" />
      <span>
        I agree to the <Link href="/terms" target="_blank" rel="noopener noreferrer" className="font-medium text-accent hover:underline">Terms of use</Link> and
        have read the <Link href="/privacy" target="_blank" rel="noopener noreferrer" className="font-medium text-accent hover:underline">Privacy policy</Link>.
      </span>
    </label>
  );
}
