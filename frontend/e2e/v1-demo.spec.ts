import { expect, test, type Page } from "@playwright/test";

// AD-131: the V1 software-team demo, end to end in a real browser against a real backend.
// The backend runs the offline stub runner, which answers each agent with "(stub) " and an echo of the chat.

const owner = { email: "owner@example.com", password: "correct horse battery" };

async function apiPost(page: Page, path: string, body: unknown) {
  const cookies = await page.context().cookies();
  const csrf = cookies.find((c) => c.name === "agentdesk_csrf")?.value ?? "";
  const r = await page.request.post(path, { data: body, headers: { "X-CSRF-Token": csrf } });
  expect(r.ok(), `${path} answered ${r.status()}`).toBeTruthy();
  return r.json();
}

test("owner runs the software-team demo", async ({ page }) => {
  // 1. First visit: create the owner account.
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Email").fill(owner.email);
  await page.getByLabel("Password").fill(owner.password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Projects" })).toBeVisible();

  // 2. Add an API key in Settings (the stub never sends it anywhere).
  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByLabel("Anthropic API key", { exact: true }).fill("sk-ant-api03-e2e-demo-key-0000");
  await page.getByRole("button", { name: "Save key" }).click();
  await expect(page.getByRole("listitem", { name: "Anthropic key ending 0000" })).toBeVisible();

  // 3. Create a project.
  await page.getByRole("link", { name: "AgentDesk" }).click();
  await page.getByLabel("New project").fill("Shop app");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("heading", { name: "Shop app", level: 1 })).toBeVisible();
  const projectUrl = page.url();

  // 4. Add the starter agents.
  await page.getByRole("link", { name: "Agents" }).click();
  await page.getByRole("button", { name: "Add starter team" }).click();
  for (const name of ["CEO", "CTO", "Tester"]) {
    await expect(page.getByRole("button", { name: new RegExp(`^Edit ${name}`) })).toBeVisible();
  }
  await expect(page.getByLabel("Project summary")).toContainText("5 agents");

  // 5. Chat with an agent; the reply streams in and stays.
  await page.getByRole("link", { name: "Chat" }).click();
  const box = page.getByLabel("Message", { exact: true });
  await box.fill("@ceo get the launch post ready");
  await box.press("Shift+Enter");
  await box.pressSequentially("Approval needed: publish the launch post");
  await box.press("Enter");
  const messages = page.getByRole("list", { name: "Messages" });
  await expect(messages.getByText(/^\(stub\) Owner: @ceo get the launch post ready/)).toBeVisible();
  await expect(messages.getByText("@ceo asks for your approval: publish the launch post")).toBeVisible();

  // 6. Approve the request from the approvals list.
  await page.getByRole("link", { name: "Approvals" }).click();
  const request = page.getByRole("listitem", { name: "publish the launch post" }).first();
  await request.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("listitem", { name: "publish the launch post" }).getByText("Approved").first()).toBeVisible();

  // 7. Approve an artifact the agents marked for review (AD-106). Agents write artifacts through the API.
  const pid = Number(projectUrl.split("/").pop());
  const artifact = await apiPost(page, `/api/projects/${pid}/artifacts`, { title: "Launch post", content: "We're live!" });
  await apiPost(page, `/api/projects/${pid}/artifacts/${artifact.id}/state`, { state: "reviewed" });
  await page.goto(`${projectUrl}/artifacts/${artifact.id}`);
  await page.getByRole("button", { name: "Approve “Launch post”" }).click();
  await expect(page.getByText("Approved", { exact: true }).first()).toBeVisible();

  // 8. Move a task across the board; the header count follows.
  await page.goto(`${projectUrl}/board`);
  await page.getByLabel("New task").fill("Write the launch post");
  await page.getByRole("button", { name: "Add" }).click();
  const card = page.getByRole("article", { name: "Write the launch post" });
  await expect(page.getByRole("region", { name: "To Do" }).getByRole("article", { name: "Write the launch post" })).toBeVisible();
  await card.getByLabel("Status of Write the launch post").selectOption("done");
  await expect(page.getByRole("region", { name: "Done" }).getByRole("article", { name: "Write the launch post" })).toBeVisible();
  await expect(page.getByLabel("Project summary")).toContainText("0 open tasks");

  // 8b. At phone width (AD-64): the chat and approvals fit the screen, and the sidebar opens as a menu.
  await page.setViewportSize({ width: 390, height: 844 });
  const sideways = () =>
    page.evaluate(
      () =>
        [...document.querySelectorAll("main, main *")].filter((el) => {
          const scrolls = el.tagName === "MAIN" || /auto|scroll/.test(getComputedStyle(el).overflowX);
          return scrolls && el.scrollWidth > el.clientWidth + 1;
        }).length,
    );
  await page.goto(projectUrl);
  await expect(page.getByLabel("Message", { exact: true })).toBeVisible();
  await expect(page.getByRole("list", { name: "Messages" }).getByText("@ceo asks for your approval: publish the launch post")).toBeVisible();
  expect(await sideways()).toBe(0);
  await expect(page.getByRole("navigation", { name: "Project sections" })).toBeHidden();
  await page.getByRole("button", { name: "Open project menu" }).click();
  const menu = page.getByRole("dialog", { name: "Project menu" });
  await menu.getByRole("link", { name: "Board" }).click();
  await expect(menu).toBeHidden();
  await expect(page).toHaveURL(/\/board$/);
  await page.getByRole("link", { name: "Approvals" }).click();
  await expect(page.getByRole("listitem", { name: "publish the launch post" }).first()).toBeVisible();
  expect(await sideways()).toBe(0);
  await page.setViewportSize({ width: 1280, height: 720 });

  // 9. Sign out; the project needs a sign-in again.
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.goto(projectUrl);
  await expect(page).toHaveURL(/\/login$/);
});
