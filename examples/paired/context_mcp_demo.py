"""Resume a fictional trial through local MCP stdio. The SDK transport is always mocked."""

import asyncio
import json
import os
import sys
from contextlib import aclosing
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


def serve() -> None:
    """Child process only: never fall back to a configured client or network transport."""
    def offline(event, args):
        if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
            raise RuntimeError("DNS disabled")
        if event in ("socket.connect", "socket.sendto"):
            # Windows asyncio can use loopback for its self-pipe.
            if sys.platform != "win32" or args[1][0] not in ("127.0.0.1", "::1"):
                raise RuntimeError("network disabled")

    sys.addaudithook(offline)
    import httpx2
    from typesafe_sdk import RetryPolicy, TypeSafeClient

    from examples.paired.context_trial_demo import scripted_ask
    from jev_mcp import server
    from jev_mcp.client import JevClient

    def respond(request):
        answers = json.loads(scripted_ask(json.loads(request.content)))["answers"]
        answer = answers["context_fit"]
        if answer["choice"] == "abstain":
            answer.update(confidence=1.0, probabilities={"abstain": 1.0, "h1": 0.0, "h2": 0.0})
        return httpx2.Response(200, json={"model": "fictional", "answers": answers,
                                          "usage": {"input_tokens": 1, "output_tokens": 0}})

    with httpx2.Client(transport=httpx2.MockTransport(respond), trust_env=False) as http, TypeSafeClient(
        api_key="fictional-only", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http,
    ) as sdk:
        gateway = JevClient(client=sdk)
        server.get_client = lambda: gateway
        server.mcp.run("stdio")


async def replay(directory: Path) -> dict:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    from examples.paired.context_trial_demo import HERE, freeze, score
    from jev_mcp.context_capture import iter_mcp_replies

    freeze(directory)
    recorded = directory / "replies.jsonl"
    recorded.touch()
    params = StdioServerParameters(
        command=sys.executable, cwd=str(ROOT), env={},
        args=["-B", "-E", "-s", "-c", "from examples.paired.context_mcp_demo import serve; serve()"],
    )

    async def capture(session, limit=None):
        rows = iter_mcp_replies(HERE / "moonshine.jsonl", directory / "plan.jsonl", recorded,
                                receipt=directory / "receipt.json", session=session, allow_raw_text=True)
        count = 0
        async with aclosing(rows):
            with recorded.open("ab") as stream:
                async for row in rows:
                    stream.write(row)
                    stream.flush()
                    count += 1
                    if count == limit:
                        break
        return count

    with open(os.devnull, "w") as log:
        async with stdio_client(params, errlog=log) as streams, ClientSession(*streams) as session:
            await session.initialize()
            before = await capture(session, 3)
            after = await capture(session)

    trial = json.loads(score(directory))
    neutral = {"selected": 0, "explicit_abstain": 3, "acoustic_guard": 0, "context_weak": 0,
               "completed_application_failure": 0, "legacy_no_usable_reply": 0}
    if ((before, after) != (3, 3) or trial["neutral"]["coverage"] != neutral
            or trial["prior"]["coverage"] != dict(neutral, selected=2, explicit_abstain=1)):
        raise ValueError("unexpected scripted coverage")
    return {"before_stop": before, "after_resume": after, "trial": trial}


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("The offline MCP demo takes no arguments.")
    sys.path.insert(0, str(ROOT))
    try:
        with TemporaryDirectory() as temp:
            result = asyncio.run(asyncio.wait_for(replay(Path(temp).resolve()), timeout=30))
    except Exception:
        sys.exit("Could not run the offline MCP demo. Check the project's SDK and MCP dependencies.")
    print(json.dumps(result, indent=2))
