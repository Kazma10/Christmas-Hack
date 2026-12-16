"""Modal deployment (owner: Person D).

  modal serve modal_app.py    # hot-reload dev URL
  modal deploy modal_app.py   # public URL for the demo
Needs a Modal secret named "anthropic" containing ANTHROPIC_API_KEY
(and optionally ONESOUL_SESSION_COOKIE, ONESOUL_MOCK=0).
"""
import modal

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements("requirements.txt")
    .add_local_python_source("soulbook", ignore=["**/__pycache__/**"])
)
app = modal.App("soulbook", image=image)


@app.function(secrets=[modal.Secret.from_name("anthropic")], timeout=300)
@modal.asgi_app()
def web():
    from soulbook.web import app as fastapi_app
    return fastapi_app


@app.function(secrets=[modal.Secret.from_name("anthropic")], timeout=300)
def book(match_id: str) -> dict:
    from soulbook import agent
    return agent.run(match_id)


@app.local_entrypoint()
def main(match_id: str = "0b6f3c2e-1111-4a4a-9a9a-000000000001"):
    result = book.remote(match_id)
    print(result["summary"])
    for step in result["trace"]:
        if step["tool"] == "create_invite" and "ics" in step["output"]:
            path = f"invite-{match_id[:8]}.ics"
            with open(path, "w") as f:
                f.write(step["output"]["ics"])
            print(f"Calendar invite saved to {path}")
