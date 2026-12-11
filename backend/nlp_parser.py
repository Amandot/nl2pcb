import re
import json
import os
from huggingface_hub import InferenceClient

# Optional HF client; only initialized if HF_TOKEN is explicitly configured
HF_MODEL = os.getenv("HF_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
client = None
if os.getenv("HF_TOKEN"):
    try:
        client = InferenceClient(model=HF_MODEL, token=os.getenv("HF_TOKEN"))
    except Exception:
        client = None

SYSTEM_PROMPT = """You are an expert electronics engineer and NLP parser.
Your task is to extract circuit specifications from user descriptions and output them strictly as JSON.

The JSON object must match this schema:
{
  "topology": "buck" | "boost" | "ldo" | "opamp_filter" | "mcu_board" | "unknown",
  "vin": number or string with unit (e.g. "12V"),
  "vout": number or string with unit (e.g. "5V"),
  "current": number or string with unit (e.g. "2A"),
  "frequency": number or string with unit (e.g. "1MHz") or empty string if not specified,
  "constraints": ["list of strings"],
  "packagePreferences": ["list of strings"]
}

If any critical parameters (topology, vin, vout) are missing, set them to "unknown".
Output ONLY valid JSON. No markdown formatting, no explanations.
"""


def regex_fallback_parse(text: str) -> dict:
    """Deterministic heuristic extraction when LLM API is unavailable or offline."""
    t = text.lower()
    topo = "unknown"
    for cand in ["buck", "boost", "ldo", "opamp_filter", "mcu_board"]:
        if cand in t:
            topo = cand
            break
    if topo == "unknown":
        if "step-down" in t or "step down" in t:
            topo = "buck"
        elif "step-up" in t or "step up" in t:
            topo = "boost"
        elif "regulator" in t or "linear" in t:
            topo = "ldo"
        elif "filter" in t or "opamp" in t:
            topo = "opamp_filter"
        elif "mcu" in t or "rp2040" in t or "stm32" in t or "microcontroller" in t:
            topo = "mcu_board"

    # Voltages
    vin = "unknown"
    vout = "unknown"

    range_match = re.search(r"(\d+(?:\.\d+)?)\s*v\s*(?:to|->|-)\s*(\d+(?:\.\d+)?)\s*v", t)
    if range_match:
        vin = f"{range_match.group(1)}V"
        vout = f"{range_match.group(2)}V"
    else:
        vin_m = re.search(r"(?:vin|input(?:\s+voltage)?|in)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*v", t)
        if vin_m:
            vin = f"{vin_m.group(1)}V"
        vout_m = re.search(r"(?:vout|output(?:\s+voltage)?|out)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*v", t)
        if vout_m:
            vout = f"{vout_m.group(1)}V"

        if vin == "unknown" or vout == "unknown":
            all_v = re.findall(r"(\d+(?:\.\d+)?)\s*v", t)
            if len(all_v) >= 2:
                v1, v2 = float(all_v[0]), float(all_v[1])
                if topo == "buck":
                    vin = f"{max(v1, v2)}V"
                    vout = f"{min(v1, v2)}V"
                elif topo == "boost":
                    vin = f"{min(v1, v2)}V"
                    vout = f"{max(v1, v2)}V"
                else:
                    vin = f"{all_v[0]}V"
                    vout = f"{all_v[1]}V"
            elif len(all_v) == 1:
                if topo == "opamp_filter":
                    vin = f"{all_v[0]}V"
                    vout = f"{all_v[0]}V"
                elif topo == "mcu_board":
                    v_single = float(all_v[0])
                    if v_single <= 3.6:
                        vin = "5V"
                        vout = f"{all_v[0]}V"
                    else:
                        vin = f"{all_v[0]}V"
                        vout = "3.3V"
                else:
                    vout = f"{all_v[0]}V"
            elif topo == "mcu_board":
                vin = "5V"
                vout = "3.3V"

    # Current
    current = "unknown"
    curr_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:a|amp|amps|amperes)", t)
    if curr_m:
        current = f"{curr_m.group(1)}A"
    else:
        curr_ma = re.search(r"(\d+(?:\.\d+)?)\s*(?:ma|milliamps)", t)
        if curr_ma:
            current = f"{float(curr_ma.group(1))/1000.0}A"

    # Frequency
    freq = ""
    freq_m = re.search(r"(\d+(?:\.\d+)?)\s*(khz|mhz|hz)", t)
    if freq_m:
        val = freq_m.group(1)
        unit = freq_m.group(2)
        if unit == "khz":
            freq = f"{val}kHz"
        elif unit == "mhz":
            freq = f"{val}MHz"
        else:
            freq = f"{val}Hz"

    constraints = []
    if "synchronous" in t:
        constraints.append("synchronous")
    if "low noise" in t:
        constraints.append("low_noise")
    if "high efficiency" in t:
        constraints.append("high_efficiency")

    return {
        "topology": topo,
        "vin": vin,
        "vout": vout,
        "current": current,
        "frequency": freq,
        "constraints": constraints,
        "packagePreferences": [],
    }


def parse_description(text: str) -> dict:
    """Parses circuit description using LLM if available, with deterministic fallback."""
    if client:
        prompt = f"User description: {text}\nExtract the specification as JSON."
        try:
            response = client.chat_completion(
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.1
            )
            content = response.choices[0].message.content.strip()
            if content.startswith("```json"):
                content = content[7:]
            if content.startswith("```"):
                content = content[3:]
            if content.endswith("```"):
                content = content[:-3]

            spec_dict = json.loads(content.strip())
            return spec_dict
        except Exception as e:
            print(f"[!] Warning: HF LLM call failed ({e}). Falling back to heuristic parser.")

    return regex_fallback_parse(text)


def is_under_confident(spec_dict: dict) -> bool:
    """Check if the parsed spec is missing critical parameters."""
    topo = str(spec_dict.get('topology', '')).lower()
    critical_keys = ['topology', 'vin', 'vout']
    if topo not in ('opamp_filter', 'mcu_board'):
        critical_keys.append('current')
    for key in critical_keys:
        val = spec_dict.get(key)
        if not val or str(val).lower() == "unknown" or str(val).strip() == "":
            return True
    return False


def generate_clarification(spec_dict: dict) -> str:
    missing = []
    topo = str(spec_dict.get('topology', '')).lower()
    if not topo or topo == 'unknown':
        missing.append("topology (e.g., buck, boost, ldo)")
    if not spec_dict.get('vin') or str(spec_dict.get('vin')).lower() == 'unknown':
        missing.append("input voltage (Vin)")
    if not spec_dict.get('vout') or str(spec_dict.get('vout')).lower() == 'unknown':
        missing.append("output voltage (Vout)")
    if topo not in ('opamp_filter', 'mcu_board') and (
        not spec_dict.get('current') or str(spec_dict.get('current')).lower() == 'unknown'
    ):
        missing.append("load current (Iout)")

    if not missing:
        return "Could you provide more specific details about your circuit requirements?"

    return f"I couldn't quite determine the {', '.join(missing)}. Could you please provide these details?"
