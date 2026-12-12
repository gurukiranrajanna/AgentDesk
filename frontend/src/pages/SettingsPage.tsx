import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import type { KeyTestResult, LlmKey } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge, Card, ErrorNote } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/input";

const keysKey = ["keys"];

/** Owner settings: LLM keys (AD-103). */
export function SettingsPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6">
      <h1 className="text-2xl font-semibold">Settings</h1>
      <KeysSection />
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
