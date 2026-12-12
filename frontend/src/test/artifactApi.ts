import { fakeApi } from "./fakeApi";
import { agent, artifact, project } from "./data";
import { signedIn } from "./session";
import type { ArtifactDetail, ArtifactVersion } from "@/lib/types";

const at = "2026-12-12T09:00:00";
const version = (n: number, content: string, by: number | null = null): ArtifactVersion => ({
  id: n, artifact_id: 1, version_number: n, content, created_by_agent_id: by, created_at: at,
});

/** A fake API holding one artifact, "Login spec", with two versions. */
export function artifactApi(start: Partial<ArtifactDetail> = {}, extra: Record<string, unknown> = {}) {
  let current = artifact({ id: 1, title: "Login spec", content: "Second draft", current_version_number: 2, ...start });
  let versions = [version(2, "Second draft", 1), version(1, "First draft", 1)];
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ id: 1, handle: "pm" })],
    "GET /api/projects/1/artifacts/1": () => current,
    "GET /api/projects/1/artifacts/1/versions": () => versions,
    "POST /api/projects/1/artifacts/1/versions": (body: { content: string }) => {
      const v = version(versions.length + 1, body.content);
      versions = [v, ...versions];
      current = { ...current, content: body.content, current_version_number: v.version_number, state: "draft" };
      return v;
    },
    ...extra,
  });
  return { ...api, get current() { return current; }, set current(a: ArtifactDetail) { current = a; } };
}

