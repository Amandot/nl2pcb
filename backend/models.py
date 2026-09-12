from pydantic import BaseModel, Field, model_validator
from typing import Optional, List, Union

class CircuitSpec(BaseModel):
    topology: str = Field(description="The topology of the circuit, e.g., 'buck', 'boost', 'ldo'")
    vin: Union[float, str] = Field(description="Input voltage")
    vout: Union[float, str] = Field(description="Output voltage")
    current: Union[float, str] = Field(description="Load current")
    frequency: Union[float, str] = Field(default="", description="Switching frequency")
    constraints: List[str] = Field(default_factory=list, description="Any specific constraints mentioned")
    packagePreferences: List[str] = Field(default_factory=list, description="Preferred packages")

    @model_validator(mode='after')
    def check_voltages(self) -> 'CircuitSpec':
        try:
            v_in_str = str(self.vin).replace('V', '').replace('v', '').strip()
            v_out_str = str(self.vout).replace('V', '').replace('v', '').strip()
            v_in = float(v_in_str)
            v_out = float(v_out_str)
        except ValueError:
            # Cannot parse as float, let it pass for now
            return self

        topo = self.topology.lower()
        if "buck" in topo and v_out >= v_in:
            raise ValueError(f"For a buck converter, Vout ({v_out}V) must be less than Vin ({v_in}V).")
        if "boost" in topo and v_out <= v_in:
            raise ValueError(f"For a boost converter, Vout ({v_out}V) must be greater than Vin ({v_in}V).")
        return self

class ParseResponse(BaseModel):
    spec: CircuitSpec

class ClarifyResponse(BaseModel):
    question: str
