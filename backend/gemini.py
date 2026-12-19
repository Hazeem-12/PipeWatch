"""Server-only Gemini client for simulated incident interpretation."""
import json
import os
import re
import urllib.error
import urllib.request

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_MODEL = "gemini-3.5-flash-lite"

class Analysis(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    summary: str = Field(min_length=1, max_length=700)
    engineering_insight: str = Field(min_length=1, max_length=900)
    potential_impact: str = Field(min_length=1, max_length=700)
    review_points: list[str] = Field(min_length=1, max_length=4)

class GeminiError(Exception):
    pass

def settings():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL).strip()
    # Restrict the path to a model identifier; never permit a user-specified URL.
    if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
        raise GeminiError("Gemini model configuration is invalid.")
    return key, model

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def generate(snapshot, key, model):
    instruction = (
        "You are PipeWatch's AI incident analyst for an educational pipeline simulation. "
        "Use only the supplied detection-time measurements. Explain the flow imbalance and "
        "pressure deficit in plain English, compare with the detection thresholds, and "
        "describe possible environmental and economic consequences qualitatively. "
        "Do not invent measurements, locations, causes, savings, or real-world severity. "
        "Provide up to four review points limited to checking the recorded measurements, "
        "reviewing incident history, and referring to qualified personnel and approved "
        "site procedures. Never provide equipment control instructions or safety-critical "
        "operating decisions. State that the event is simulated and AI output is advisory. "
        "Respond only as the requested JSON object."
    )
    payload = {
        "systemInstruction": {"parts": [{"text": instruction}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps(snapshot, allow_nan=False)}]}],
        "generationConfig": {
            "temperature": 0.2, "maxOutputTokens": 1400,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "summary": {"type": "STRING"},
                    "engineering_insight": {"type": "STRING"},
                    "potential_impact": {"type": "STRING"},
                    "review_points": {"type": "ARRAY", "items": {"type": "STRING"}, "minItems": 1, "maxItems": 4},
                },
                "required": ["summary", "engineering_insight", "potential_impact", "review_points"]
            }
        }
    }
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key}, method="POST"
    )
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=20) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("Response too large")
        candidate = json.loads(raw)["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise ValueError("Incomplete response")
        content = "".join(p["text"] for p in candidate["content"]["parts"]
                          if "text" in p and not p.get("thought"))
        report = Analysis.model_validate_json(content)
        if any(not 1 <= len(p.strip()) <= 400 for p in report.review_points):
            raise ValueError("Invalid review point")
        return report.model_dump()
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise GeminiError("Gemini quota is temporarily unavailable. Try again later.") from None
        if exc.code in (400, 401, 403, 404):
            raise GeminiError("Gemini rejected the request. Ask the administrator to check the API key and model.") from None
        raise GeminiError("Gemini is temporarily unavailable. Leak monitoring is still active.") from None
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise GeminiError("Could not receive a complete Gemini analysis. Leak monitoring is still active.") from None
