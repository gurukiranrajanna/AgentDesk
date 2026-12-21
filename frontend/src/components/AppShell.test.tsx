import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { screen, within } from "@testing-library/react";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { signedIn } from "@/test/session";

describe("AgentDesk logo and name (AD-153)", () => {
  it("shows the logo and the name in place of the AD tile", async () => {
    fakeApi({ ...signedIn, "GET /api/projects": [] });
    renderApp("/");
    const home = await screen.findByRole("link", { name: "AgentDesk" });
    const logo = home.querySelector("img");
    expect(logo).toHaveAttribute("src", "/agentdesk-logo.png");
    expect(within(home).getByText("AgentDesk")).toBeInTheDocument();
    expect(within(home).queryByText("AD")).not.toBeInTheDocument();
  });

  it("uses the logo as the browser tab icon", () => {
    const html = readFileSync(resolve(__dirname, "../../index.html"), "utf8");
    expect(html).toContain('<link rel="icon" type="image/png" href="/favicon.png" />');
  });

  it("ships the logo files", () => {
    for (const name of ["agentdesk-logo.png", "favicon.png"]) {
      const png = readFileSync(resolve(__dirname, "../../public", name));
      expect(png.subarray(1, 4).toString("ascii")).toBe("PNG");
    }
  });
});
