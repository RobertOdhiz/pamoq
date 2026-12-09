import type { SchemaTable } from "@/lib/api";

type Completion = { label: string; insert: string; detail: string };
type Token = { text: string; start: number; end: number };

const keywords = [
  "SELECT", "DISTINCT", "AS", "FROM", "JOIN", "INNER JOIN", "LEFT JOIN", "ON", "WHERE",
  "AND", "OR", "IS NULL", "IS NOT NULL", "IN", "BETWEEN", "LIKE", "ILIKE", "GROUP BY",
  "HAVING", "ORDER BY", "ASC", "DESC", "LIMIT", "OFFSET", "WITH", "UNION ALL", "CASE", "WHEN",
  "THEN", "ELSE", "END",
];
const functions = ["COUNT", "SUM", "AVG", "MIN", "MAX", "COALESCE", "NULLIF", "ROUND", "DATE_TRUNC", "EXTRACT"];
const reserved = new Set(keywords.flatMap((keyword) => keyword.toLowerCase().split(" ")));
const identifier = /^(?:[a-z_][\w$]*|")/i;
const sourceKeywords = new Set(["from", "join"]);

export function sqlIdentifier(name: string) {
  return `"${name.replaceAll('"', '""')}"`;
}

export function starterSql(table?: string) {
  return table ? `SELECT *\nFROM ${sqlIdentifier(table)}\nLIMIT 100;` : "SELECT 1;";
}

function unquote(text: string) {
  return text.startsWith('"') ? text.slice(1).replace(/"$/, "").replaceAll('""', '"') : text.toLowerCase();
}

function tokenize(sql: string): Token[] {
  return Array.from(sql.matchAll(/--[^\n]*|\/\*[\s\S]*?(?:\*\/|$)|'(?:''|[^'])*(?:'|$)|"(?:""|[^"])*(?:"|$)|[A-Za-z_][\w$]*|[.,();]/g),
    (match) => ({ text: match[0], start: match.index, end: match.index + match[0].length }));
}

function tableReferences(tokens: Token[], tables: SchemaTable[]) {
  const references = new Map<string, SchemaTable>();
  for (const [index, token] of tokens.entries()) {
    if (!sourceKeywords.has(token.text.toLowerCase())) continue;
    const name = tokens[index + 1];
    if (!name || !identifier.test(name.text)) continue;
    const qualified = tokens[index + 2]?.text === ".";
    const actual = qualified ? tokens[index + 3] : name;
    const table = actual && tables.find((candidate) => candidate.table === unquote(actual.text));
    if (!table) continue;
    references.set(table.table, table);
    const afterName = index + (qualified ? 4 : 2);
    const alias = tokens[tokens[afterName]?.text.toLowerCase() === "as" ? afterName + 1 : afterName];
    if (alias && identifier.test(alias.text) && !reserved.has(alias.text.toLowerCase())) {
      references.set(unquote(alias.text), table);
    }
  }
  return references;
}

export function sqlCompletions(sql: string, cursor: number, tables: SchemaTable[], preferred?: string) {
  const tokens = tokenize(sql);
  const current = tokens.find((token) => token.start < cursor && token.end >= cursor);
  const start = current && identifier.test(current.text) ? current.start : cursor;
  const end = current && identifier.test(current.text) ? current.end : cursor;
  if (current && /^(?:--|\/\*|')/.test(current.text)) return { start, end, items: [] };
  const prefix = unquote(sql.slice(start, cursor)).toLowerCase();
  const before = tokens.filter((token) => token.end <= start);
  const previous = before.at(-1)?.text.toLowerCase() ?? "";
  const qualifier = previous === "." && before.at(-2) ? unquote(before.at(-2)!.text) : null;
  const references = tableReferences(tokens, tables);
  const tableItems = tables.map((table) => ({ label: table.table, insert: sqlIdentifier(table.table), detail: table.name }));
  const sources = references.size > 0 ? [...new Set(references.values())] : tables.filter((table) => table.table === preferred);
  const columnTables = qualifier ? [references.get(qualifier) ?? tables.find((table) => table.table === qualifier)].filter(Boolean) as SchemaTable[]
    : sources.length ? sources : tables;
  const columns = columnTables.flatMap((table) => table.columns.map((column) => ({
    label: column.name, insert: sqlIdentifier(column.name), detail: `${table.table} · ${column.type}`,
  })));
  const commands = keywords.map((keyword) => ({ label: keyword, insert: `${keyword} `, detail: "Keyword" }));
  const expressions = functions.map((fn) => ({ label: fn, insert: `${fn}(`, detail: "Function" }));
  let choices: Completion[];
  if (qualifier) choices = columns;
  else if (sourceKeywords.has(previous)) choices = tableItems;
  else if (previous === ";") choices = [];
  else if (!before.length) choices = commands.filter((item) => item.label === "SELECT" || item.label === "WITH");
  else choices = [...columns, ...commands, ...expressions];
  const seen = new Set<string>();
  const items = choices.filter((item) => {
    const label = item.label.toLowerCase();
    if (!label.startsWith(prefix) || label === prefix || seen.has(label)) return false;
    seen.add(label);
    return true;
  }).slice(0, 8);
  return { start, end, items };
}
