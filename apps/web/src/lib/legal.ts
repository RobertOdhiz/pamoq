// Must match apps/api/src/pamoq/legal.py. If they drift, sign-up asks the user to reload.
export const TERMS_VERSION = "2026-11-14";
export const PRIVACY_VERSION = "2026-11-14";
export const LEGAL_UPDATED = "14 November 2026";

// Shown in the legal pages and onboarding. Set NEXT_PUBLIC_DATA_REGION in production.
export const DATA_REGION = process.env.NEXT_PUBLIC_DATA_REGION ?? "the region where this pamoq installation is hosted";

// Placeholders the operator must replace before launch (kept obvious on purpose)
export const COMPANY = {
  name: process.env.NEXT_PUBLIC_COMPANY_NAME ?? "[Company legal name]",
  address: process.env.NEXT_PUBLIC_COMPANY_ADDRESS ?? "[Registered address]",
  privacyEmail: process.env.NEXT_PUBLIC_PRIVACY_EMAIL ?? "[privacy contact email]",
  country: process.env.NEXT_PUBLIC_COMPANY_COUNTRY ?? "[Country of registration]",
};

export const COOKIE_PREFS = "pamoq_cookie_prefs";
export const COPYRIGHT_YEAR = 2026;
