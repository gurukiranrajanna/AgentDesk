# Testing AgentDesk

Backend: `cd backend && pytest` (runs offline with the stub runner, no API key needed).
Frontend: `cd frontend && npm test`.

The `backend/tests/acceptance/` folder holds one module per testing ticket. Each module checks that ticket's
acceptance sentence end to end through the HTTP API. The focused unit tests for each feature live beside it in
`backend/tests/`.

| Ticket | Acceptance | Tests |
| --- | --- | --- |
| AD-121 | Every @ form and both limits have a passing test | `acceptance/test_ad121_routing.py`, `test_mentions.py`, `test_delegation_limits.py`, `test_unknown_handle.py` |
| AD-122 | All four project actions, duplicate handle rejection and the five starter agents | `acceptance/test_ad122_projects_agents.py`, `test_projects_api.py`, `test_agents_api.py`, `test_starter_template.py` |
| AD-123 | Every reply has a run record, paging returns the right pages, bad input returns the standard error | `acceptance/test_ad123_runs_history_errors.py`, `test_run_log.py`, `test_messages_api.py`, `test_error_format.py`, `test_validation.py` |
| AD-124 | An approval moves an artifact from reviewed to approved; earlier versions are never changed | `acceptance/test_ad124_artifacts.py`, `test_artifact_*.py`; frontend `ArtifactsPage.test.tsx`, `ArtifactPage.test.tsx`, `ArtifactActions.test.tsx` |
| AD-125 | Moving a card through the API and the board changes the same status | `acceptance/test_ad125_tasks.py`, `test_tasks.py`, `test_task_api.py`; frontend `BoardPage.test.tsx`, `TaskPage.test.tsx` |
| AD-126 | Nothing runs before approval, only the owner can approve, a decided request cannot change | `acceptance/test_ad126_approvals.py`, `test_approval_api.py`, `test_approval_card.py`; frontend `ApprovalsPage.test.tsx` |
| AD-127 | A flow result shows in the chat and a timeout shows a clear error | `acceptance/test_ad127_flows.py`, `test_flow_*.py`, `test_create_issue_flow.py`, `test_daily_standup_flow.py`; frontend `FlowLauncher.test.tsx`, `SidebarFlows.test.tsx` |
| AD-128 | Each control has a test that fails when the control is removed | `scripts/check_security_tests.py` (switches off 15 controls one by one and expects their tests to fail), `acceptance/test_ad128_security.py`, the `test_*` module named after each control |
| AD-129 | A run after the cap is refused with a chat message; a new cap applies on the next run | `acceptance/test_ad129_spend_cap.py`, `test_spend_cap.py`, `test_settings_api.py`, `test_run_usage_cost.py`; frontend `SpendCap.test.tsx` |
| AD-130 | The suite runs offline with the stub runner; a slow provider call stops at the timeout | `acceptance/test_ad130_runner_streaming.py`, `test_stub_runner.py`, `test_sse_stream.py`, `test_llm_timeouts.py`, `test_claude_runner.py`; frontend `ChatStream.test.tsx` |
| AD-131 | The software-team demo runs end to end on the laptop | `frontend/e2e/v1-demo.spec.ts` (Playwright) |

## End-to-end browser test (AD-131)

```
cd frontend
npx playwright install chromium   # once
npm run e2e
```

The test starts its own backend (`frontend/e2e/backend.sh`: stub runner, a throwaway database in a temporary
folder, secrets made up for the run) on port 8765 and a dev server on port 5174, so it doesn't touch your real
database or keys and needs no Claude key. It walks through the demo: create the owner account, add a key,
create a project, add the starter team, chat with @ceo, approve the request, approve an artifact, move a task
to Done and sign out. Set `AGENTDESK_PYTHON` if your Python with the backend installed isn't `python3`.
