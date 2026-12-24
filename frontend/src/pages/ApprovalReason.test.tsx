import { screen, within } from "@testing-library/react";
import { render } from "@testing-library/react";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { approval, project } from "@/test/data";
import { signedIn } from "@/test/session";
import { ApprovalReason } from "@/pages/project/ChatPage";

describe("why an approval asks (AD-161)", () => {
  it("says why the step stopped", () => {
    render(<ApprovalReason reason="Calling a flow sends a request outside AgentDesk." />);
    expect(screen.getByText("Why it asks:")).toBeInTheDocument();
    expect(screen.getByText("Calling a flow sends a request outside AgentDesk.")).toBeInTheDocument();
  });

  it("shows the reason on the approvals page, and nothing for older requests", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/projects": [project({ id: 1, name: "Shop app" })],
      "GET /api/approvals": [
        approval({ id: 1, project_id: 1, description: "run @flow:deploy", status: "pending",
          action_type: "call_flow", reason: "Calling a flow sends a request outside AgentDesk." }),
        approval({ id: 2, project_id: 1, description: "Send the newsletter", status: "pending" }),
      ],
    });
    renderApp("/approvals");
    const items = await screen.findAllByRole("listitem");
    expect(within(items[0]).getByText("Calling a flow sends a request outside AgentDesk.")).toBeInTheDocument();
    expect(within(items[1]).queryByText("Why it asks:")).not.toBeInTheDocument();
  });
});
