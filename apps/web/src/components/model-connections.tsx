"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Alert, Button, Spinner } from "@/components/ui";
import { api } from "@/lib/api";

const PROVIDERS = {
  claude: "Claude",
  chatgpt: "ChatGPT (OpenAI)",
  groq: "Groq",
  openrouter: "OpenRouter",
  gemini: "Gemini",
} as const;

type Provider = keyof typeof PROVIDERS;
type ModelSettings = {
  primary: Provider | null;
  connections: { provider: Provider; verified_at: string }[];
};

const endpoint = "/workspace/models";
const fieldStyle = "rounded-lg border border-line bg-background px-3 py-2.5 text-base";

export function ModelConnections() {
  const [settings, setSettings] = useState<ModelSettings | null>(null);
  const [provider, setProvider] = useState<Provider>("claude");
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  useEffect(() => {
    api<ModelSettings>(endpoint)
      .then(setSettings)
      .catch(() => setError("Could not load AI provider settings. Reload to try again."));
  }, []);

  async function update(path: string, init: RequestInit, message: string) {
    setBusy(true);
    setError("");
    setStatus("");
    try {
      setSettings(await api<ModelSettings>(endpoint + path, init));
      setStatus(message);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update AI providers.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const saved = await update(
      `/connections/${provider}`,
      { method: "PUT", body: JSON.stringify({ api_key: apiKey.trim() }) },
      `${PROVIDERS[provider]} passed the connection test and is linked.`,
    );
    if (saved) setApiKey("");
  }

  if (!settings) return error ? <Alert>{error}</Alert> : <Spinner />;

  return (
    <div className="flex flex-col gap-5 rounded-xl border border-line bg-surface p-5">
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium">Primary provider</span>
        <select className={fieldStyle} value={settings.primary ?? ""} disabled={busy}
          onChange={(event) => {
            const next = event.target.value as Provider | "";
            void update("/primary", {
              method: "PUT", body: JSON.stringify({ provider: next || null }),
            }, "Primary provider updated.");
          }}>
          <option value="">Platform AI</option>
          {settings.connections.map(({ provider: linked }) => (
            <option key={linked} value={linked}>{PROVIDERS[linked]}</option>
          ))}
        </select>
        <span className="text-muted">Platform AI may respond slowly. If your provider reaches its usage limit, switch here.</span>
      </label>

      {settings.connections.length > 0 && (
        <ul aria-label="Linked AI providers" className="divide-y divide-line">
          {settings.connections.map(({ provider: linked }) => (
            <li key={linked} className="flex items-center justify-between gap-3 py-2 text-sm">
              <span>{PROVIDERS[linked]} <span className="text-muted">· Verified</span></span>
              <button type="button" disabled={busy} className="text-muted underline"
                aria-label={`Disconnect ${PROVIDERS[linked]}`}
                onClick={() => void update(`/connections/${linked}`, { method: "DELETE" },
                  `${PROVIDERS[linked]} disconnected.`)}>
                Disconnect
              </button>
            </li>
          ))}
        </ul>
      )}

      <form onSubmit={connect} className="flex flex-col gap-3 border-t border-line pt-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium">Provider to link</span>
            <select className={fieldStyle} value={provider} disabled={busy}
              onChange={(event) => { setProvider(event.target.value as Provider); setApiKey(""); }}>
              {Object.entries(PROVIDERS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium">Provider API key</span>
            <input className={fieldStyle} type="password" autoComplete="off" value={apiKey} required
              maxLength={4096} disabled={busy} onChange={(event) => setApiKey(event.target.value)} />
          </label>
        </div>
        <p className="text-sm text-muted">
          We test the key with a sample prompt. When selected, the provider receives the data context needed for analysis.
        </p>
        <div>
          <Button type="submit" disabled={busy || !apiKey.trim()}>
            {busy && <Spinner />} Test and link
          </Button>
        </div>
      </form>
      {error && <Alert>{error}</Alert>}
      <p role="status" className={status ? "text-sm" : "sr-only"}>{status}</p>
    </div>
  );
}
