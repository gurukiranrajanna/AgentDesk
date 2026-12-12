import { api, ApiError } from "./api";
import { fakeApi, apiError } from "@/test/fakeApi";

describe("api client (AD-96)", () => {
  afterEach(() => {
    document.cookie = "agentdesk_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  });

  it("sends the CSRF cookie back as a header on changes", async () => {
    document.cookie = "agentdesk_csrf=tok%3D1; path=/";
    const { calls } = fakeApi({ "POST /api/projects": { id: 2, name: "x" } });
    await api.projects.create({ name: "x" });
    expect(calls[0].headers["X-CSRF-Token"]).toBe("tok=1");
    expect(calls[0].body).toEqual({ name: "x" });
  });

  it("doesn't send the CSRF header on reads", async () => {
    const { calls } = fakeApi({ "GET /api/projects": [] });
    await api.projects.list();
    expect(calls[0].headers["X-CSRF-Token"]).toBeUndefined();
  });

  it("turns the API's error body into an ApiError with field details", async () => {
    fakeApi({
      "POST /api/projects/1/agents": () => {
        throw apiError(409, "That handle is taken.", [{ field: "handle", message: "@pm is already used." }]);
      },
    });
    const err = await api.agents.create(1, { name: "a", handle: "pm", colour: "#000000", system_prompt: "" }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.message).toBe("That handle is taken.");
    expect(err.fieldMessage("handle")).toBe("@pm is already used.");
  });

  it("builds query strings and skips empty values", async () => {
    const { calls } = fakeApi({ "GET /api/projects/1/messages": { items: [], next_cursor: null } });
    await api.messages.list(1, undefined, 20);
    expect(calls[0].path).toBe("/api/projects/1/messages?limit=20");
  });
});
