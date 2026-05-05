from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(
    title="Radar Decisões API - Backend Core",
    description="Motor de Ingestão e Agentes Financeiros",
    version="1.0.0"
)

# Permitir rotas do Frontend (Next.js)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatRequest(BaseModel):
    message: str
    context: str = None

@app.get("/")
def health_check():
    return {"status": "ok", "service": "Core Engine API"}

@app.post("/api/v1/chat")
def copiloto_chat(request: ChatRequest):
    # TODO: Integrar com LangChain e Agente LLM
    return {
        "response": f"Processando sua requisição via IA sobre: {request.message}"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api.main:app", host="0.0.0.0", port=8000, reload=True)
