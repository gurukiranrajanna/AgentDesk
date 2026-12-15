"""Run the AgentDesk server: `python -m app`.

V1 listens on 127.0.0.1 only (AD-20). There is deliberately no option to
bind another address, so the server cannot be reached from the network.
"""
import uvicorn

from app.config import get_settings

HOST = "127.0.0.1"


def main() -> None:
    settings = get_settings()
    uvicorn.run("app.main:create_app", factory=True, host=HOST, port=settings.port, proxy_headers=False)


if __name__ == "__main__":
    main()
