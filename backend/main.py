from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ValidationError
from models import CircuitSpec, ParseResponse, ClarifyResponse
from nlp_parser import parse_description, is_under_confident, generate_clarification
import uvicorn

app = FastAPI(title="NL2PCB NLP Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ParseRequest(BaseModel):
    text: str

@app.post("/api/nlp/parse", response_model=ParseResponse)
def parse_text(request: ParseRequest):
    try:
        raw_dict = parse_description(request.text)
        
        if is_under_confident(raw_dict):
            raise HTTPException(status_code=400, detail="Under-confident parse. Please use /api/nlp/clarify.")
            
        spec = CircuitSpec(**raw_dict)
        return ParseResponse(spec=spec)
        
    except ValidationError as ve:
        raise HTTPException(status_code=422, detail=f"Validation error: {ve.errors()}")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/nlp/clarify", response_model=ClarifyResponse)
def clarify_text(request: ParseRequest):
    try:
        raw_dict = parse_description(request.text)
        if not is_under_confident(raw_dict):
            return ClarifyResponse(question="The specification looks complete to me. Are there any other constraints you'd like to add?")
            
        question = generate_clarification(raw_dict)
        return ClarifyResponse(question=question)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
