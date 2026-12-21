import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import type { KeyTestResult, LlmKey, LlmProvider, NewKey, Settings } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, ErrorNote } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/input";

const keysKey = ["keys"];
const providersKey = ["llm-providers"];

/** Owner settings: LLM keys (AD-103, AD-158) and the daily spend cap (AD-79). */
export function SettingsPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6">
      <h1 className="text-2xl font-semibold">Settings</h1>
      <Card className="flex items-center justify-between gap-4">
        <div>
          <h2 className="font-semibold">Connections</h2>
          <ConnectionsSummary />
        </div>
        <Link to="/settings/connections" className="text-sm font-medium text-primary hover:underline">
          Open connections
        </Link>
      </Card>
      <KeysSection />
      <SpendSection />
    </div>
  );
}

/** AD-114: how each connection stands, at a glance. AD-156 adds Discord once it's connected. */
function ConnectionsSummary() {
  const slack = useQuery({ queryKey: ["slack"], queryFn: api.slack.status });
  const discord = useQuery({ queryKey: ["discord"], queryFn: api.discord.status });
  const s = slack.data;
  let text = "Connect Slack to talk to your agents there.";
  if (s?.connected && s.status === "broken") text = "Slack needs reconnecting.";
  else if (s?.connected) {
    text = `Slack: connected to ${s.team_name || "your workspace"}`;
    text += s.notify_channel_id ? `, notifications in #${s.notify_channel_name}.` : ".";
  }
  const d = discord.data;
  let discordText = "";
  if (d?.connected && d.status === "broken") discordText = "Discord needs reconnecting.";
  else if (d?.connected) discordText = `Discord: connected to ${d.guild_name || "your server"}.`;
  return (
    <div className="text-sm text-muted-foreground">
      <p>{text}</p>
      {discordText && <p>{discordText}</p>}
    </div>
  );
}

/** Short words under each provider's name in the picker (AD-158). */
const PROVIDER_BLURB: Record<string, string> = {
  anthropic: "Claude models",
  openai: "ChatGPT models",
  gemini: "Gemini models",
  ollama: "Local models, no key",
  openrouter: "Many models, one key",
};

/** What an API key from each provider starts with, as a hint in the key box. */
const KEY_PLACEHOLDER: Record<string, string> = {
  anthropic: "sk-ant-…",
  openai: "sk-…",
  gemini: "AIza…",
  openrouter: "sk-or-…",
};

function providerName(providers: LlmProvider[] | undefined, id: string) {
  return providers?.find((p) => p.id === id)?.name ?? id;
}

/** AD-103 key entry, redesigned for several providers in AD-158. */
function KeysSection() {
  const keys = useQuery({ queryKey: keysKey, queryFn: api.keys.list });
  const providers = useQuery({ queryKey: providersKey, queryFn: api.keys.providers });
  return (
    <Card className="space-y-5">
      <div>
        <h2 className="font-semibold">LLM keys</h2>
        <p className="text-sm text-muted-foreground">
          Add a key for each model provider you want your agents to use. Keys are stored encrypted on this computer, and
          AgentDesk only ever shows their last four characters. Agents use the default key unless their project has its
          own.
        </p>
      </div>
      <ErrorNote error={keys.error ?? providers.error} />
      {keys.data && keys.data.length > 0 && (
        <ul aria-label="Saved keys" className="space-y-2">
          {keys.data.map((k) => (
            <KeyRow key={k.id} llmKey={k} name={providerName(providers.data, k.provider)} />
          ))}
        </ul>
      )}
      {providers.data && providers.data.length > 0 && keys.data && (
        <AddKeyForm providers={providers.data} first={keys.data.length === 0} />
      )}
    </Card>
  );
}

function ProviderPicker({
  providers,
  value,
  onChange,
}: {
  providers: LlmProvider[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <div role="radiogroup" aria-label="Provider" className="grid grid-cols-2 gap-2 sm:grid-cols-5">
      {providers.map((p) => {
        const selected = p.id === value;
        return (
          <button
            key={p.id}
            type="button"
            role="radio"
            aria-checked={selected}
            disabled={!p.available}
            title={p.available ? undefined : "Ollama works only when AgentDesk runs on your own computer."}
            onClick={() => onChange(p.id)}
            className={cn(
              "flex flex-col items-start rounded-md border px-3 py-2 text-left transition-colors focus-visible:outline-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-50",
              selected ? "border-primary bg-primary/10" : "border-border hover:bg-muted",
            )}
          >
            <span className="text-sm font-medium">{p.name}</span>
            <span className="text-xs text-muted-foreground">{PROVIDER_BLURB[p.id] ?? ""}</span>
          </button>
        );
      })}
    </div>
  );
}

function AddKeyForm({ providers, first }: { providers: LlmProvider[]; first: boolean }) {
  const client = useQueryClient();
  const [providerId, setProviderId] = useState(providers.find((p) => p.available)?.id ?? "anthropic");
  const provider = providers.find((p) => p.id === providerId) ?? providers[0];
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState(provider.default_model);
  const [baseUrl, setBaseUrl] = useState(provider.default_base_url);
  const [makeDefault, setMakeDefault] = useState(first);
  const [saved, setSaved] = useState("");
  const add = useMutation({
    mutationFn: (body: NewKey) => api.keys.create(body),
    onSuccess: (k) => {
      setSaved(`${provider.name} key saved.`);
      setModel(provider.default_model);
      setBaseUrl(provider.default_base_url);
      setMakeDefault(false);
      client.invalidateQueries({ queryKey: keysKey });
      client.invalidateQueries({ queryKey: ["project"] });
      return k;
    },
  });
  const fieldError = (name: string) => (add.error instanceof ApiError ? add.error.fieldMessage(name) : undefined);
  const keyProblem = fieldError("api_key");
  const modelProblem = fieldError("model");
  const urlProblem = fieldError("base_url");

  function pick(id: string) {
    const next = providers.find((p) => p.id === id);
    if (!next) return;
    setProviderId(id);
    setModel(next.default_model);
    setBaseUrl(next.default_base_url);
    setApiKey("");
    setSaved("");
    add.reset();
  }

  const ready = (!provider.needs_key || apiKey.trim() !== "") && (provider.default_model !== "" || model.trim() !== "");

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!ready) return;
    const body: NewKey = { provider: provider.id, is_default: makeDefault || first };
    if (provider.needs_key) body.api_key = apiKey.trim();
    if (model.trim() && model.trim() !== provider.default_model) body.model = model.trim();
    if (provider.takes_base_url && baseUrl.trim()) body.base_url = baseUrl.trim();
    setApiKey(""); // don't keep the key in the page longer than the request needs
    setSaved("");
    add.mutate(body);
  }

  return (
    <form onSubmit={onSubmit} aria-label="Add a key" className="space-y-4 border-t border-border pt-4">
      <h3 className="text-sm font-semibold">{first ? "Add your first key" : "Add a key"}</h3>
      <ProviderPicker providers={providers} value={provider.id} onChange={pick} />
      <div className="grid gap-3 sm:grid-cols-2">
        {provider.needs_key ? (
          <Field id="api-key" label={`${provider.name} API key`} error={keyProblem}>
            {(p) => (
              <Input
                {...p}
                type="password"
                autoComplete="off"
                spellCheck={false}
                placeholder={KEY_PLACEHOLDER[provider.id] ?? ""}
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
              />
            )}
          </Field>
        ) : (
          <Field
            id="base-url"
            label="Ollama server address"
            hint="Ollama needs no key. Start it on this computer, then save."
            error={urlProblem}
          >
            {(p) => (
              <Input {...p} spellCheck={false} value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
            )}
          </Field>
        )}
        <Field
          id="key-model"
          label="Model"
          hint={provider.default_model ? `Default: ${provider.default_model}` : "Enter the model name, such as openai/gpt-6-luna."}
          error={modelProblem}
        >
          {(p) => (
            <Input
              {...p}
              spellCheck={false}
              placeholder={provider.default_model || "provider/model"}
              value={model}
              onChange={(e) => setModel(e.target.value)}
            />
          )}
        </Field>
      </div>
      {!first && (
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={makeDefault} onChange={(e) => setMakeDefault(e.target.checked)} />
          Make it the default key
        </label>
      )}
      {add.error && !keyProblem && !modelProblem && !urlProblem && <ErrorNote error={add.error} />}
      <div className="flex items-center gap-3">
        <Button type="submit" className="shrink-0 whitespace-nowrap" disabled={!ready || add.isPending}>
          {provider.needs_key ? "Save key" : "Save Ollama"}
        </Button>
        {saved && (
          <span role="status" className="text-sm text-success">
            {saved}
          </span>
        )}
      </div>
    </form>
  );
}

function ModelEditor({ llmKey, onDone }: { llmKey: LlmKey; onDone: () => void }) {
  const client = useQueryClient();
  const [model, setModel] = useState(llmKey.model);
  const change = useMutation({
    mutationFn: () => api.keys.changeModel(llmKey.id, model.trim()),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keysKey });
      client.invalidateQueries({ queryKey: ["project"] });
      onDone();
    },
  });
  const problem = change.error instanceof ApiError ? change.error.fieldMessage("model") : undefined;
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (model.trim()) change.mutate();
      }}
    >
      <div className="min-w-48 flex-1">
        <Field id={`model-${llmKey.id}`} label="Model" error={problem}>
          {(p) => <Input {...p} spellCheck={false} value={model} onChange={(e) => setModel(e.target.value)} />}
        </Field>
      </div>
      <Button type="submit" size="sm" disabled={!model.trim() || change.isPending}>
        Save model
      </Button>
      <Button size="sm" variant="ghost" onClick={onDone}>
        Cancel
      </Button>
      {!problem && <ErrorNote error={change.error} />}
    </form>
  );
}

function KeyRow({ llmKey, name }: { llmKey: LlmKey; name: string }) {
  const client = useQueryClient();
  const refresh = () => {
    client.invalidateQueries({ queryKey: keysKey });
    client.invalidateQueries({ queryKey: ["project"] });
  };
  const [result, setResult] = useState<KeyTestResult | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [editing, setEditing] = useState(false);
  const test = useMutation({ mutationFn: () => api.keys.test(llmKey.id), onSuccess: setResult });
  const makeDefault = useMutation({ mutationFn: () => api.keys.makeDefault(llmKey.id), onSuccess: refresh });
  const remove = useMutation({ mutationFn: () => api.keys.remove(llmKey.id), onSuccess: refresh });
  const label = llmKey.last4 ? `key ending ${llmKey.last4}` : `server at ${llmKey.base_url ?? ""}`;

  return (
    <li aria-label={`${name} ${label}`} className="space-y-2 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{name}</span>
        {llmKey.is_default && <Badge>Default</Badge>}
        <span className="font-mono text-xs text-muted-foreground">{llmKey.model}</span>
        <span className="font-mono text-xs text-muted-foreground">
          {llmKey.last4 ? `•••• ${llmKey.last4}` : llmKey.base_url}
        </span>
        <div className="ml-auto flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => test.mutate()} disabled={test.isPending}>
            {test.isPending ? "Testing…" : "Test key"}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setEditing(true)} disabled={editing}>
            Change model
          </Button>
          {!llmKey.is_default && (
            <Button size="sm" variant="ghost" onClick={() => makeDefault.mutate()} disabled={makeDefault.isPending}>
              Make default
            </Button>
          )}
          {confirm ? (
            <span className="flex items-center gap-1 text-sm" role="group" aria-label={`Remove ${label}?`}>
              <Button size="sm" variant="destructive" onClick={() => remove.mutate()} disabled={remove.isPending}>
                Remove
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirm(false)}>
                Keep
              </Button>
            </span>
          ) : (
            <Button size="sm" variant="ghost" className="text-destructive" onClick={() => setConfirm(true)}>
              Remove
            </Button>
          )}
        </div>
      </div>
      {editing && <ModelEditor llmKey={llmKey} onDone={() => setEditing(false)} />}
      {result && (
        <p role="status" className={result.ok ? "text-sm text-success" : "text-sm text-destructive"}>
          {result.ok ? `The key works${result.model ? ` (${result.model})` : ""}.` : (result.error?.message ?? "The key didn't work.")}
        </p>
      )}
      <ErrorNote error={test.error ?? makeDefault.error ?? remove.error} />
    </li>
  );
}

const settingsKey = ["settings"];

function money(n: number) {
  return `$${n.toFixed(2)}`;
}

function SpendSection() {
  const settings = useQuery({ queryKey: settingsKey, queryFn: api.settings.get });
  return (
    <Card className="space-y-4">
      <div>
        <h2 className="font-semibold">Daily spend cap</h2>
        <p className="text-sm text-muted-foreground">
          Agents stop and wait once today's model costs reach the cap. The day resets at midnight in your time zone.
        </p>
      </div>
      <ErrorNote error={settings.error} />
      {settings.data && (
        <>
          <p aria-label="Spend today" className="text-sm">
            Spent today: {money(settings.data.spend_today_usd)}
            {settings.data.daily_spend_cap_usd === null
              ? " · no cap set"
              : ` of ${money(settings.data.daily_spend_cap_usd)}`}
          </p>
          <SpendForm current={settings.data} />
        </>
      )}
    </Card>
  );
}

function SpendForm({ current }: { current: Settings }) {
  const client = useQueryClient();
  const [cap, setCap] = useState(current.daily_spend_cap_usd === null ? "" : String(current.daily_spend_cap_usd));
  const [timezone, setTimezone] = useState(current.timezone);
  const [saved, setSaved] = useState(false);
  const save = useMutation({
    mutationFn: () =>
      api.settings.update({
        daily_spend_cap_usd: cap.trim() === "" ? null : Number(cap),
        timezone: timezone.trim(),
      }),
    onSuccess: (data) => {
      client.setQueryData(settingsKey, data);
      setCap(data.daily_spend_cap_usd === null ? "" : String(data.daily_spend_cap_usd));
      setTimezone(data.timezone);
      setSaved(true);
    },
  });
  const error = save.error instanceof ApiError ? save.error : null;
  const capError = error?.fieldMessage("daily_spend_cap_usd");
  const zoneError = error?.fieldMessage("timezone");
  const badNumber = cap.trim() !== "" && !(Number(cap) >= 0);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (badNumber) return;
    setSaved(false);
    save.mutate();
  }

  return (
    <form onSubmit={submit} className="space-y-3" noValidate>
      <Field
        id="spend-cap"
        label="Cap in US dollars per day"
        hint="Leave empty for no cap."
        error={badNumber ? "Enter a number of dollars, such as 5 or 2.50." : capError}
      >
        {(props) => (
          <Input
            {...props}
            inputMode="decimal"
            value={cap}
            onChange={(e) => {
              setCap(e.target.value);
              setSaved(false);
            }}
          />
        )}
      </Field>
      <Field id="spend-timezone" label="Time zone" error={zoneError}>
        {(props) => (
          <Input
            {...props}
            value={timezone}
            onChange={(e) => {
              setTimezone(e.target.value);
              setSaved(false);
            }}
          />
        )}
      </Field>
      {!capError && !zoneError && <ErrorNote error={save.error} />}
      <div className="flex items-center gap-3">
        <Button type="submit" disabled={save.isPending || badNumber}>
          Save cap
        </Button>
        {saved && (
          <span role="status" className="text-sm text-success">
            Saved.
          </span>
        )}
      </div>
    </form>
  );
}
