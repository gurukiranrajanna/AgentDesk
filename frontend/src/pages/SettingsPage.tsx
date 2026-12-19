import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import type { KeyTestResult, LlmKey, Settings } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge, Card, ErrorNote } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/input";

const keysKey = ["keys"];

/** Owner settings: LLM keys (AD-103) and the daily spend cap (AD-79). */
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

function KeysSection() {
  const keys = useQuery({ queryKey: keysKey, queryFn: api.keys.list });
  return (
    <Card className="space-y-4">
      <div>
        <h2 className="font-semibold">LLM keys</h2>
        <p className="text-sm text-muted-foreground">
          Your Anthropic API key is stored encrypted on this computer. AgentDesk only ever shows its last four characters.
        </p>
      </div>
      <ErrorNote error={keys.error} />
      {keys.data && keys.data.length > 0 && (
        <ul className="space-y-2">
          {keys.data.map((k) => (
            <KeyRow key={k.id} llmKey={k} />
          ))}
        </ul>
      )}
      <AddKeyForm first={keys.data?.length === 0} />
    </Card>
  );
}

function AddKeyForm({ first }: { first: boolean }) {
  const client = useQueryClient();
  const [value, setValue] = useState("");
  const add = useMutation({
    mutationFn: (apiKey: string) => api.keys.create(apiKey),
    onSuccess: () => client.invalidateQueries({ queryKey: keysKey }),
  });
  const problem = add.error instanceof ApiError ? add.error.fieldMessage("api_key") : undefined;
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const apiKey = value.trim();
    setValue(""); // don't keep the key in the page longer than the request needs
    if (apiKey) add.mutate(apiKey);
  };
  return (
    <form onSubmit={onSubmit} className="space-y-2">
      <Field id="api-key" label={first ? "Add your Anthropic API key" : "Add another key"} error={problem}>
        {(p) => (
          <div className="flex gap-2">
            <Input
              {...p}
              type="password"
              autoComplete="off"
              spellCheck={false}
              placeholder="sk-ant-…"
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
            <Button type="submit" disabled={!value.trim() || add.isPending}>
              Save key
            </Button>
          </div>
        )}
      </Field>
      {add.error && !problem && <ErrorNote error={add.error} />}
    </form>
  );
}

function KeyRow({ llmKey }: { llmKey: LlmKey }) {
  const client = useQueryClient();
  const refresh = () => {
    client.invalidateQueries({ queryKey: keysKey });
    client.invalidateQueries({ queryKey: ["project"] });
  };
  const [result, setResult] = useState<KeyTestResult | null>(null);
  const [confirm, setConfirm] = useState(false);
  const test = useMutation({ mutationFn: () => api.keys.test(llmKey.id), onSuccess: setResult });
  const makeDefault = useMutation({ mutationFn: () => api.keys.makeDefault(llmKey.id), onSuccess: refresh });
  const remove = useMutation({ mutationFn: () => api.keys.remove(llmKey.id), onSuccess: refresh });
  const label = `key ending ${llmKey.last4}`;

  return (
    <li aria-label={`Anthropic ${label}`} className="space-y-2 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm">•••• {llmKey.last4}</span>
        <span className="text-sm text-muted-foreground">Anthropic</span>
        {llmKey.is_default && <Badge>Default</Badge>}
        <div className="ml-auto flex gap-2">
          <Button size="sm" variant="outline" onClick={() => test.mutate()} disabled={test.isPending}>
            {test.isPending ? "Testing…" : "Test key"}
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
