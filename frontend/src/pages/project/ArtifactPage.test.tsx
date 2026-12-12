import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "@/test/render";
import { artifactApi } from "@/test/artifactApi";

describe("artifact viewer and editor (AD-25)", () => {
  it("shows the current text and the version history", async () => {
    artifactApi();
    renderApp("/projects/1/artifacts/1");
    expect(await screen.findByRole("heading", { name: "Login spec" })).toBeInTheDocument();
    expect(screen.getByLabelText("Artifact content")).toHaveTextContent("Second draft");
    const history = screen.getByRole("complementary", { name: "Version history" });
    const items = await within(history).findAllByRole("button");
    expect(items.map((b) => b.getAttribute("aria-label"))).toEqual(["Version 2, current, by @pm", "Version 1, by @pm"]);
  });

  it("edits the text into a new version, which goes back to draft", async () => {
    const { calls } = artifactApi({ state: "reviewed" });
    renderApp("/projects/1/artifacts/1");
    const user = userEvent.setup();
    expect(await screen.findByText("Reviewed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const box = screen.getByLabelText("Artifact text");
    await user.clear(box);
    await user.type(box, "Third draft");
    await user.click(screen.getByRole("button", { name: "Save new version" }));
    expect(await screen.findByLabelText("Artifact content")).toHaveTextContent("Third draft");
    expect(await screen.findByText("Draft")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Version 3, current, by you" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ content: "Third draft" });
  });

  it("shows an older version and restores it as a new one", async () => {
    const { calls } = artifactApi();
    renderApp("/projects/1/artifacts/1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Version 1, by @pm" }));
    expect(screen.getByLabelText("Artifact content")).toHaveTextContent("First draft");
    expect(screen.getByRole("status")).toHaveTextContent("You're looking at version 1");
    await user.click(screen.getByRole("button", { name: "Restore this version" }));
    expect(screen.getByLabelText("Artifact text")).toHaveValue("First draft");
    await user.click(screen.getByRole("button", { name: "Save new version" }));
    expect(await screen.findByRole("button", { name: "Version 3, current, by you" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ content: "First draft" });
  });

  it("can cancel an edit without saving", async () => {
    const { calls } = artifactApi();
    renderApp("/projects/1/artifacts/1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.type(screen.getByLabelText("Artifact text"), " more");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByLabelText("Artifact content")).toHaveTextContent("Second draft");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
});
