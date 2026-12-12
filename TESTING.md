# Testing AgentDesk

Backend: `cd backend && pytest` (runs offline with the stub runner, no API key needed).
Frontend: `cd frontend && npm test`.

The `backend/tests/acceptance/` folder holds one module per testing ticket. Each module checks that ticket's
acceptance sentence end to end through the HTTP API. The focused unit tests for each feature live beside it in
`backend/tests/`.

| Ticket | Acceptance | Tests |
| --- | --- | --- |
| AD-121 | Every @ form and both limits have a passing test | `acceptance/test_ad121_routing.py`, `test_mentions.py`, `test_delegation_limits.py`, `test_unknown_handle.py` |
