import json
from huggingface_hub import InferenceClient

client = InferenceClient(model="meta-llama/Meta-Llama-3-8B-Instruct")

SYSTEM_PROMPT = """You are an expert electronics engineer and NLP parser.
Your task is to extract circuit specifications from user descriptions and output them strictly as JSON.

The JSON object must match this schema:
{
  "topology": "buck" | "boost" | "ldo" | "unknown",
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

def parse_description(text: str) -> dict:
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
        raise ValueError(f"Failed to parse LLM response: {str(e)}")

def is_under_confident(spec_dict: dict) -> bool:
    """Check if the parsed spec is missing critical parameters."""
    critical_keys = ['topology', 'vin', 'vout']
    for key in critical_keys:
        val = spec_dict.get(key)
        if not val or str(val).lower() == "unknown" or str(val).strip() == "":
            return True
    return False

def generate_clarification(spec_dict: dict) -> str:
    missing = []
    if not spec_dict.get('topology') or str(spec_dict.get('topology')).lower() == 'unknown':
        missing.append("topology (e.g., buck, boost)")
    if not spec_dict.get('vin') or str(spec_dict.get('vin')).lower() == 'unknown':
        missing.append("input voltage (Vin)")
    if not spec_dict.get('vout') or str(spec_dict.get('vout')).lower() == 'unknown':
        missing.append("output voltage (Vout)")
        
    if not missing:
        return "Could you provide more specific details about your circuit requirements?"
        
    return f"I couldn't quite determine the {', '.join(missing)}. Could you please provide these details?"
