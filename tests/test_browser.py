import json
import subprocess
import sys


def test_browser_demo_needs_only_pydantic():
    """The demo runs where the server's packages do not exist, so importing them must fail."""
    code = """
import sys
for name in ("fastapi", "openai", "anthropic", "dotenv", "chromadb", "uvicorn"):
    sys.modules[name] = None
from app.browser import handle
print(handle("api/ask", '{"question": "How long is maternity leave?"}'))
print(handle("api/calculators/mileage_claim", '{"kilometres": 10}'))
print(handle("api/calculators/mileage_claim", '{"kilometres": -1}'))
print(len(handle("api/policies")), len(handle("api/calculators")), handle("api/gaps"))
"""
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    answer, claim, bad, _ = run.stdout.strip().split("\n")
    assert json.loads(answer)["ok"]["citations"][0]["id"] == "LV-4.1"
    assert json.loads(claim)["ok"]["values"] == {"claim_kes": 350}
    assert "kilometres" in json.loads(bad)["error"]
