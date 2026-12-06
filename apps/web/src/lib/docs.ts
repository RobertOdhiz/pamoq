// The public help pages (/docs): their order, and every screenshot with its highlighted areas.
// Boxes are [left, top, width, height] in % of the screenshot, measured from the live page when the
// screenshots were taken, so they stay sharp at any size. Screenshots use invented sample data.

export type DocPage = { slug: string; title: string; description: string };

export const DOC_GROUPS: { title: string; pages: DocPage[] }[] = [
  {
    title: "Start here",
    pages: [
      { slug: "", title: "Getting started", description: "What pamoq does, and the four steps from your data to answers." },
    ],
  },
  {
    title: "Connect your data",
    pages: [
      { slug: "upload", title: "Upload a file", description: "Bring in a CSV or Excel file and check what pamoq tidied before anything is saved." },
      { slug: "google-sheets", title: "Connect Google Sheets", description: "Link a sheet privately with a service account, or with a view-only link." },
      { slug: "apis", title: "Connect an API or link", description: "Pull JSON or CSV from an address or several API routes, with Postman-style auth, headers and parameters (read-only GET)." },
      { slug: "payments", title: "Payments and M-Pesa", description: "Paystack and Flutterwave with a secret key, read-only, and M-Pesa statements from the Org Portal." },
      { slug: "databases", title: "Connect a database", description: "PostgreSQL, MySQL, MariaDB or MongoDB with a read-only account over verified TLS. Query it live, or keep a replica in pamoq that stays in sync." },
    ],
  },
  {
    title: "Prepare and maintain",
    pages: [
      { slug: "cleaning", title: "What pamoq cleans", description: "Every fix pamoq makes to your data, and how to review or undo it." },
      { slug: "syncing", title: "Keeping data up to date", description: "Sync schedules, time zones and syncing on demand." },
    ],
  },
  {
    title: "Explore and report",
    pages: [
      { slug: "dashboards", title: "Dashboards and questions", description: "Read your dashboard, ask questions in plain words, and choose which columns are analysed." },
      { slug: "compare", title: "Compare and relate data", description: "Link datasets, ask questions across them, and compare them side by side." },
      { slug: "sql-and-layouts", title: "Your own SQL, charts and layouts", description: "Write and check SQL, see your tables, and take full control of every chart and dashboard." },
    ],
  },
];

export const DOCS = DOC_GROUPS.flatMap((group) => group.pages);

export const docHref = (slug: string) => (slug ? `/docs/${slug}` : "/docs");

export type Mark = { box: [number, number, number, number]; label: string };
export type ShotInfo = { src: string; width: number; height: number; alt: string; marks: Mark[] };

const wide = { width: 1394, height: 836 };
const short = { width: 1394, height: 780 };

export const SHOTS = {
  home: {
    src: "/docs/home.jpg", ...wide, alt: "pamoq's Your data page listing datasets, with the main navigation at the top",
    marks: [
      { box: [23.9, 1.2, 6.7, 5.26], label: "Connections: everything pamoq keeps in sync" },
      { box: [30.71, 1.2, 6.47, 5.26], label: "Compare: questions and comparisons across datasets" },
      { box: [67.57, 0.84, 9.92, 5.98], label: "Search (⌘K or Ctrl+K) jumps anywhere" },
      { box: [77.2, 0.72, 9.09, 6.22], label: "Add data: upload, Google Sheets, links, APIs and databases" },
      { box: [86.01, 0.96, 3.44, 5.74], label: "Your account: profile, password, settings, sign out" },
    ],
  },
  account: {
    src: "/docs/account.jpg", ...short, alt: "The account menu open, showing profile, password and settings shortcuts",
    marks: [
      { box: [86.15, 1.28, 3.16, 5.64], label: "Click your initials" },
      { box: [70.37, 6.92, 18.94, 46.79], label: "Profile, password, settings, privacy and sign out" },
    ],
  },
  addData: {
    src: "/docs/add-data.jpg", ...wide, alt: "The Add data page with the list of sources on the left and the upload area on the right",
    marks: [
      { box: [10.55, 25.24, 20.37, 42.34], label: "Pick where your data is" },
      { box: [35.01, 37.32, 52.37, 17.7], label: "Drop a file here, or click to choose one" },
      { box: [58, 55.26, 13.92, 3.35], label: "No file? Try the sample data" },
    ],
  },
  uploadReview: {
    src: "/docs/upload-review.jpg", ...wide, alt: "The Check your data step showing the dataset name and per-column controls",
    marks: [
      { box: [35.01, 48.8, 33, 10.05], label: "Name the dataset" },
      { box: [36.08, 71.29, 1.72, 2.87], label: "Keep or drop a column" },
      { box: [36.08, 74.52, 15.6, 3.19], label: "Use it in dashboards and questions (with what pamoq thinks it holds)" },
      { box: [36.08, 77.47, 8.75, 4.25], label: "Change the column's type" },
    ],
  },
  uploadFixes: {
    src: "/docs/upload-fixes.jpg", ...wide, alt: "The list of fixes pamoq made, one per column, each with an Applied switch",
    marks: [
      { box: [37.3, 0.48, 44.01, 6.94], label: "How much pamoq tidied" },
      { box: [80.53, 8.97, 5.77, 3.35], label: "Untick Applied to keep a column exactly as it was" },
      { box: [75.83, 87.68, 11.19, 3.83], label: "Show only the rows that changed" },
    ],
  },
  uploadDiff: {
    src: "/docs/upload-diff.jpg", ...wide, alt: "The preview with changed cells highlighted and their original values struck through",
    marks: [
      { box: [44.84, 28.42, 5.81, 3.31], label: "How many cells changed in this column" },
      { box: [35.37, 32.5, 17.04, 6.31], label: "New value, with the original struck through underneath" },
      { box: [35.15, 83.25, 11.25, 5.98], label: "Create the dashboard" },
    ],
  },
  dashboard: {
    src: "/docs/dashboard.jpg", ...wide, alt: "A dataset page with the question box, suggested questions, tabs and headline numbers",
    marks: [
      { box: [11.6, 31.6, 71.8, 6.4], label: "Ask a question in your own words" },
      { box: [11.91, 38.76, 76.18, 9.09], label: "Or start from a suggestion" },
      { box: [10.69, 62.08, 78.62, 5.5], label: "Dashboard, the raw Data, Columns, and What was cleaned" },
    ],
  },
  answer: {
    src: "/docs/answer.jpg", ...wide, alt: "An answer with its chart and the list of checks each agent made",
    marks: [
      { box: [12.2, 3.95, 75.61, 6.79], label: "Your question and the answer in one sentence" },
      { box: [79.58, 11.69, 8.22, 4.55], label: "Switch between chart and table" },
      { box: [13.06, 35.86, 73.89, 62.68], label: "How it was calculated: every check, including rewrites the checkers asked for" },
    ],
  },
  columns: {
    src: "/docs/columns.jpg", ...wide, alt: "The Columns tab listing each column, what it holds and why",
    marks: [
      { box: [10.69, 44.83, 78.62, 3.35], label: "pamoq's one-line reading of the dataset" },
      { box: [11.62, 55.11, 2.3, 3.83], label: "Switch a column in or out of analysis" },
      { box: [30.05, 54.4, 12.01, 5.92], label: "What the column holds" },
      { box: [10.69, 90.88, 13.39, 5.74], label: "Rebuild the dashboard with your choice" },
    ],
  },
  columnReview: {
    src: "/docs/column-review.jpg", ...short, alt: "The Columns tab's list of what pamoq changed in each column, with a renamed column and Use original name",
    marks: [
      { box: [10.69, 11.03, 78.62, 4.1], label: "Everything pamoq changed in your columns" },
      { box: [11.91, 20.13, 5.78, 3.08], label: "See the exact cells for that column" },
      { box: [24.1, 72.44, 63.85, 3.08], label: "A rename, with its original header" },
      { box: [77.86, 72.18, 10.23, 3.59], label: "Undo the rename" },
      { box: [17.84, 93.01, 2.15, 3.85], label: "Rename any column yourself" },
    ],
  },
  command: {
    src: "/docs/command.jpg", ...wide, alt: "A dashboard request typed in the question box, with the change it made and an Undo button",
    marks: [
      { box: [11.91, 17.82, 71.5, 6.46], label: "Type a question, or a change to the dashboard" },
      { box: [10.69, 30.62, 78.62, 10.29], label: "What changed, in plain words" },
      { box: [81.89, 32.66, 4.48, 3.35], label: "Undo puts the dashboard back as it was" },
    ],
  },
  customise: {
    src: "/docs/customise.jpg", ...wide, alt: "The dashboard in Customise mode with move, size, chart and hide controls on each card",
    marks: [
      { box: [12.2, 10.14, 36.15, 5.38], label: "Drag the handle, or use the arrows, to move a card" },
      { box: [18.51, 10.26, 6.25, 4.07], label: "Size: small, medium or large" },
      { box: [40.99, 10.14, 5.06, 4.31], label: "Change the chart type and columns" },
      { box: [45.77, 10.14, 2.58, 4.31], label: "Hide the card" },
      { box: [71.8, 1.41, 10.47, 5.74], label: "Go back to pamoq's layout" },
      { box: [82.26, 1.41, 7.05, 5.74], label: "Done: every change is already saved" },
    ],
  },
  sqlCheck: {
    src: "/docs/sql-check.jpg", ...wide, alt: "The SQL editor with a misspelled column underlined and the exact error below it, next to the list of tables",
    marks: [
      { box: [10.69, 1.91, 17.95, 5.02], label: "Switch between asking in words and writing SQL" },
      { box: [11.91, 8.97, 56.67, 20.33], label: "The editor: mistakes are underlined where they are" },
      { box: [11.91, 29.78, 56.67, 5.74], label: "The exact problem, with line and column" },
      { box: [52.98, 36, 15.59, 5.98], label: "Ask the AI for improvements" },
      { box: [69.15, 8.97, 18.94, 62.2], label: "Your tables and columns; click one to insert it" },
    ],
  },
  chartCustom: {
    src: "/docs/chart-custom.jpg", ...wide, alt: "A query result switched to a share chart using the chart controls",
    marks: [
      { box: [72.28, 54.46, 7.3, 3.83], label: "Customise any chart" },
      { box: [12.98, 62.05, 24.2, 4.55], label: "Number, bars, line, share or table" },
      { box: [37.76, 59.96, 7.03, 6.64], label: "Which column goes along the axis" },
      { box: [12.2, 67.91, 75.61, 10.05], label: "The chart updates straight away and is saved" },
    ],
  },
  cleaned: {
    src: "/docs/cleaned.jpg", ...wide, alt: "The What was cleaned tab showing changed cells as before and after pairs",
    marks: [
      { box: [81.5, 56.6, 7.9, 3.1], label: "Red with − is the original, green with + is what pamoq stored" },
      { box: [10.69, 60.41, 78.62, 4.55], label: "Show one column's changes only" },
      { box: [15.25, 70.22, 11.38, 7.95], label: "A changed cell: before and after" },
    ],
  },
  sheets: {
    src: "/docs/sheets.jpg", ...wide, alt: "The Google Sheets form with the sheet link field and the access options",
    marks: [
      { box: [35.15, 37.56, 52.08, 12.68], label: "Paste the link of the tab you want" },
      { box: [35.15, 51.67, 52.08, 32.3], label: "Choose private (service account) or anyone with the link" },
      { box: [37.73, 66.75, 49.5, 5.02], label: "Share the sheet with this email as a Viewer" },
    ],
  },
  sheetTabs: {
    src: "/docs/sheet-tabs.jpg", ...short, alt: "The Which tabs? picker listing a spreadsheet's tabs, three with data and one with headers only",
    marks: [
      { box: [35.15, 13.9, 25, 3.6], label: "pamoq reads every tab of the spreadsheet" },
      { box: [35.15, 16.67, 52.08, 24.87], label: "Tabs with data, tabs you choose, or only the tab in the link" },
      { box: [35.37, 42.44, 51.65, 9.87], label: "Each tab: size, columns and whether it has data" },
      { box: [35.37, 70.51, 51.65, 9.74], label: "Left out, with the reason (you can still choose it)" },
    ],
  },
  database: {
    src: "/docs/database.jpg", width: 750, height: 828,
    alt: "The Database form: where the data stays, the replica and change-log settings, and the tables pamoq can read",
    marks: [
      { box: [2.5, 4.6, 95.9, 18.6], label: "Keep the data in your database (live) or a replica in pamoq" },
      { box: [2.5, 24.2, 95.9, 24.9], label: "PostgreSQL replicas can follow the change log once it's set up" },
      { box: [2.5, 51.4, 32.8, 5.1], label: "Checks the account can only read, then lists the tables" },
      { box: [2.5, 61.4, 95.9, 38.6], label: "Untick tables you don't want analysed" },
    ],
  },
  serviceAccount: {
    src: "/docs/service-account.jpg", ...wide, alt: "Settings, Google access, with the form for adding a service account key",
    marks: [
      { box: [10.69, 2.39, 14.35, 29.19], label: "Settings sections" },
      { box: [29.12, 43.42, 53.23, 8.13], label: "The three steps in Google Cloud" },
      { box: [29.12, 52.03, 53.23, 18.66], label: "Upload the JSON key file, or paste its contents" },
    ],
  },
  jsonLink: {
    src: "/docs/json-link.jpg", ...wide, alt: "The JSON or CSV link form with an address and a Bearer token in the Request settings",
    marks: [
      { box: [35.15, 25.36, 52.08, 9.57], label: "The full address of the CSV file or JSON list" },
      { box: [36.37, 40.67, 49.64, 3.35], label: "Always GET: pamoq only reads" },
      { box: [36.37, 50, 49.64, 8.61], label: "How the API checks who you are" },
      { box: [36.37, 59.09, 49.64, 11.24], label: "The token or key, stored encrypted" },
    ],
  },
  apiRoutes: {
    src: "/docs/api-routes.jpg", ...wide, alt: "The API with routes form with a base address, routes and the Request settings",
    marks: [
      { box: [35.15, 12.68, 52.08, 9.57], label: "Base address: the part every route shares" },
      { box: [35.15, 23.68, 52.08, 22.97], label: "Routes, one per line; {id} fetches per record" },
      { box: [35.15, 48.09, 52.08, 48.44], label: "Request settings used for every route" },
    ],
  },
  requestAuth: {
    src: "/docs/request-auth.jpg", ...wide, alt: "The Authorization tab set to API key, with the header name, where to add it, and the key",
    marks: [
      { box: [36.37, 52.39, 49.64, 3.35], label: "Every request is a GET" },
      { box: [36.37, 56.22, 49.64, 5.02], label: "Authorization, Headers and Query params" },
      { box: [36.37, 61.72, 49.64, 8.61], label: "Auth type: none, Bearer token, API key or Basic" },
      { box: [36.37, 70.81, 49.64, 8.61], label: "The key's name, and whether it goes in a header or the address" },
      { box: [36.37, 79.9, 49.64, 11.24], label: "The key itself: masked, encrypted, never shown again" },
    ],
  },
  requestParams: {
    src: "/docs/request-params.jpg", ...short, alt: "The Query params tab with one parameter and the request preview below",
    marks: [
      { box: [36.37, 40.77, 49.64, 5.38], label: "The count shows how many headers and parameters are set" },
      { box: [36.37, 49.74, 49.64, 5.9], label: "Name and value, sent with every request" },
      { box: [81.49, 51.09, 1.79, 3.21], label: "Tick Secret to store the value encrypted" },
      { box: [36.37, 62.82, 49.64, 11.6], label: "Preview exactly what will be sent (secrets masked)" },
    ],
  },
  schedule: {
    src: "/docs/schedule.jpg", ...short, alt: "A connection card with Sync now and the schedule editor open",
    marks: [
      { box: [66.89, 45.64, 7.55, 6.41], label: "Sync now, any time" },
      { box: [52.94, 55.13, 33.72, 44.45], label: "Every few hours, at set times on chosen days, or only when you ask" },
    ],
  },
  links: {
    src: "/docs/links.jpg", ...short, alt: "Suggested links between datasets with Confirm and Not related buttons",
    marks: [
      { box: [10.69, 22.31, 13.94, 6.41], label: "Look for links again" },
      { box: [10.69, 33.85, 78.62, 14.1], label: "A suggested link: which columns, why, and how many values match" },
      { box: [45.01, 36.03, 7.28, 3.59], label: "Same records (safe to join) or Same groups (compare only)" },
      { box: [71.77, 37.69, 8.48, 6.41], label: "Confirm it, or mark it Not related" },
    ],
  },
  compare: {
    src: "/docs/compare.jpg", ...short, alt: "The Compare side by side builder with two datasets and a monthly chart",
    marks: [
      { box: [10.69, 21.79, 78.62, 4.87], label: "By month, by a shared column, or totals" },
      { box: [10.69, 27.69, 78.62, 23.59], label: "One row per dataset: what to measure and which date" },
      { box: [10.69, 52.31, 7.14, 6.15], label: "Compare" },
    ],
  },
} satisfies Record<string, ShotInfo>;
