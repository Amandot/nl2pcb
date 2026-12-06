"""
gemini_nlp_service.py
---------------------
Gemini-backed NLP parser for NL2PCB.

Uses the google-genai SDK (google.genai) with model gemini-2.0-flash to convert
natural-language circuit descriptions into structured CircuitSpec JSON.

Returns one of:
  {"status": "ok",      "spec": {...}}
  {"status": "clarify", "question": "..."}

If GEMINI_API_KEY is absent or the call fails, falls back to the existing
regex-based parse_description() from nlp_parser.py.
"""

import json
import logging
import os
from typing import Optional

from dotenv import load_dotenv

# Load backend/.env so GEMINI_API_KEY is available even when the process
# is started from the repo root.
_ENV_PATH = os.path.join(os.path.dirname(__file__), ".env")
load_dotenv(_ENV_PATH, override=False)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

_PARSE_SYSTEM = """\
You are an expert electronics engineer and PCB design assistant.
Your task is to extract circuit specifications from user descriptions and output them as strict JSON.

Return EXACTLY one of these two shapes — no markdown, no code fences, no commentary:

Shape A (all key parameters can be identified):
{
  "status": "ok",
  "spec": {
    "topology": "buck" | "boost" | "ldo" | "opamp_filter" | "mcu_board",
    "vin":  <number or string like "12V">,
    "vout": <number or string like "5V">,
    "current": <number or string like "2A">,
    "frequency": <number or string like "500kHz", or "" if not applicable>,
    "constraints": [<list of strings>],
    "packagePreferences": [<list of strings>]
  }
}

Shape B (critical parameters are missing or ambiguous):
{
  "status": "clarify",
  "question": "<single concise question asking for the missing parameters>"
}

Rules:
- topology must be one of: buck, boost, ldo, opamp_filter, mcu_board. If unknown use Shape B.
- For buck, boost, ldo: vin and vout are required for Shape A. If missing, use Shape B.
- For opamp_filter: supply voltage (vin, default "5V" if not stated) and cutoff frequency (frequency, e.g. "10kHz") are key; set vout equal to vin if not stated.
- For mcu_board: if USB or 5V input is mentioned, vin="5V" and vout="3.3V" (or stated VDD); if neither vin nor vout is stated, default vin="5V", vout="3.3V".
- current is required for Shape A. If missing, default to "1A" and use Shape A.
- frequency is optional (empty string is fine).
- constraints and packagePreferences default to empty lists.
- For Shape B write one clear question that asks for ALL missing info at once.
- Output ONLY the JSON object. No other text.
"""

_CLARIFY_SYSTEM = """\
You are an expert electronics engineer assisting a user who wants to design a PCB.
Based on their ambiguous circuit description, ask ONE concise question that requests
ALL the missing parameters needed to identify: topology, input voltage, output voltage,
load current.

Output ONLY a JSON object:
{"question": "<your single clarifying question>"}

No markdown, no extra text.
"""


# ---------------------------------------------------------------------------
# Gemini client (lazy-initialised)
# ---------------------------------------------------------------------------

_genai_client = None  # google.genai.Client instance, if available


def _get_client():
    """Return a lazily-created google.genai.Client, or None if unavailable."""
    global _genai_client
    if _genai_client is not None:
        return _genai_client

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        logger.warning("GEMINI_API_KEY not set — GeminiNLPService will use regex fallback.")
        return None

    try:
        from google import genai  # type: ignore
        from google.genai import types as genai_types  # type: ignore
        _genai_client = genai.Client(
            api_key=api_key,
            http_options=genai_types.HttpOptions(timeout=15000),
        )
        logger.info("GeminiNLPService: google.genai client initialised (gemini-3.5-flash-lite).")
        return _genai_client
    except ImportError:
        logger.error("google-genai package not installed. Run: pip install google-genai")
        return None
    except Exception as exc:
        logger.error("Failed to initialise google.genai client: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _gemini_generate(system_prompt: str, user_text: str, model: Optional[str] = None) -> Optional[str]:
    """Call Gemini and return raw text output, or None on failure."""
    client = _get_client()
    if client is None:
        return None

    if model is None:
        model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    try:
        from google.genai import types as genai_types  # type: ignore

        response = client.models.generate_content(
            model=model,
            contents=user_text,
            config=genai_types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                temperature=0.1,
                max_output_tokens=4096,
            ),
        )
        return response.text
    except Exception as exc:
        logger.error("Gemini API call failed: %s", exc)
        return None


def _parse_json_response(raw: str) -> dict:
    """Strip markdown fences (just in case) and parse JSON."""
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        # Drop first and last fence lines
        text = "\n".join(lines[1:-1]) if len(lines) > 2 else text
    return json.loads(text)


# ---------------------------------------------------------------------------
# Fallback to existing regex parser
# ---------------------------------------------------------------------------

def _regex_fallback_parse(text: str) -> dict:
    """Use the existing nlp_parser.py as fallback."""
    try:
        from backend.nlp_parser import parse_description, is_under_confident, generate_clarification  # type: ignore
    except ImportError:
        from nlp_parser import parse_description, is_under_confident, generate_clarification  # type: ignore

    raw = parse_description(text)
    if is_under_confident(raw):
        question = generate_clarification(raw)
        return {"status": "clarify", "question": question}
    return {"status": "ok", "spec": raw}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

class GeminiNLPService:
    """
    Stateless service.  All methods are classmethods so callers don't need
    to manage an instance.
    """

    @classmethod
    def parse(cls, text: str) -> dict:
        """
        Parse a natural-language circuit description.

        Returns:
            {"status": "ok",      "spec": {<CircuitSpec fields>}}
          or
            {"status": "clarify", "question": "<question string>"}
        """
        raw = _gemini_generate(_PARSE_SYSTEM, text)
        if raw is None:
            logger.info("Gemini unavailable — using regex fallback for parse.")
            return _regex_fallback_parse(text)

        try:
            data = _parse_json_response(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            logger.error("Failed to parse Gemini JSON response: %s | raw=%r", exc, raw)
            return _regex_fallback_parse(text)

        status = data.get("status")
        if status == "ok" and "spec" in data:
            return {"status": "ok", "spec": data["spec"]}
        elif status == "clarify" and "question" in data:
            return {"status": "clarify", "question": data["question"]}
        else:
            logger.warning("Unexpected Gemini response shape: %r — using regex fallback.", data)
            return _regex_fallback_parse(text)

    @classmethod
    def clarify(cls, text: str) -> dict:
        """
        Generate a clarifying question for an ambiguous description.

        Returns:
            {"question": "<question string>"}
        """
        raw = _gemini_generate(_CLARIFY_SYSTEM, text)
        if raw is None:
            # Fallback: use regex path
            try:
                from backend.nlp_parser import parse_description, generate_clarification  # type: ignore
            except ImportError:
                from nlp_parser import parse_description, generate_clarification  # type: ignore
            raw_dict = parse_description(text)
            return {"question": generate_clarification(raw_dict)}

        try:
            data = _parse_json_response(raw)
            return {"question": data.get("question", "Could you provide more details about your circuit?")}
        except (json.JSONDecodeError, ValueError) as exc:
            logger.error("Failed to parse Gemini clarify response: %s | raw=%r", exc, raw)
            return {"question": "Could you provide more details about the input/output voltage and load current?"}
