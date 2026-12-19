import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { signedIn } from "@/test/session";
import type { Settings } from "@/lib/types";

function setup(start: Settings = { daily_spend_cap_usd: 5, timezone: "Asia/Kolkata", spend_today_usd: 1.234 }) {
  let current = start;
  const api = fakeApi({
    ...signedIn,
    "GET /api/keys": [],
    "GET /api/keys/providers": [],
    "GET /api/settings": () => current,
    "PATCH /api/settings": (body: Partial<Settings>) => {
      current = { ...current, ...body };
      return current;
    },
  });
  return { ...api, current: () => current };
}

describe("daily spend cap (AD-79)", () => {
  it("shows the current cap and today's spend", async () => {
    setup();
    renderApp("/settings");
    expect(await screen.findByLabelText("Spend today")).toHaveTextContent("Spent today: $1.23 of $5.00");
    expect(screen.getByLabelText("Cap in US dollars per day")).toHaveValue("5");
    expect(screen.getByLabelText("Time zone")).toHaveValue("Asia/Kolkata");
  });

  it("saves a new cap and the page shows it", async () => {
    const { calls } = setup();
    renderApp("/settings");
    const user = userEvent.setup();
    const box = await screen.findByLabelText("Cap in US dollars per day");
    await user.clear(box);
    await user.type(box, "12.5");
    await user.click(screen.getByRole("button", { name: "Save cap" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.");
    expect(screen.getByLabelText("Spend today")).toHaveTextContent("of $12.50");
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ daily_spend_cap_usd: 12.5, timezone: "Asia/Kolkata" });
  });

  it("removes the cap when the box is left empty", async () => {
    const { calls } = setup();
    renderApp("/settings");
    const user = userEvent.setup();
    await user.clear(await screen.findByLabelText("Cap in US dollars per day"));
    await user.click(screen.getByRole("button", { name: "Save cap" }));
    expect(await screen.findByText(/no cap set/)).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ daily_spend_cap_usd: null });
  });

  it("won't send something that isn't a number", async () => {
    const { calls } = setup();
    renderApp("/settings");
    const user = userEvent.setup();
    const box = await screen.findByLabelText("Cap in US dollars per day");
    await user.clear(box);
    await user.type(box, "lots");
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a number of dollars");
    expect(screen.getByRole("button", { name: "Save cap" })).toBeDisabled();
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  });

  it("shows the server's message for an unknown time zone", async () => {
    const { routes } = setup();
    routes["PATCH /api/settings"] = () => {
      throw apiError(422, "Check the highlighted fields.", [{ field: "body.timezone", message: "Use a time zone name such as Asia/Kolkata or UTC." }]);
    };
    renderApp("/settings");
    const user = userEvent.setup();
    const zone = await screen.findByLabelText("Time zone");
    await user.clear(zone);
    await user.type(zone, "Mars/Base");
    await user.click(screen.getByRole("button", { name: "Save cap" }));
    expect(await screen.findByText("Use a time zone name such as Asia/Kolkata or UTC.")).toBeInTheDocument();
    expect(zone).toHaveAttribute("aria-invalid", "true");
  });
});
