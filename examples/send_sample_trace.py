import os

from oxobserve import configure, flush, track


configure(
    endpoint=os.getenv("OXOBSERVE_ENDPOINT", "http://localhost:8000"),
    api_key=os.getenv("OXOBSERVE_API_KEY"),
    async_mode=False,
)


@track(model="gemma4", session_id="demo-session", tags=["demo", "local"])
def ask(prompt: str) -> str:
    return "0xObserve captured this response."


if __name__ == "__main__":
    ask("Explain what 0xObserve records.")
    flush()
    print("Sample trace sent.")
