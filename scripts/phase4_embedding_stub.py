import hashlib

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()


class EmbeddingRequest(BaseModel):
    model: str
    input: list[str]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/embeddings")
def embeddings(request: EmbeddingRequest) -> dict[str, object]:
    data = []
    for index, text in enumerate(request.input):
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        vector = [((digest[offset] / 255.0) * 2.0) - 1.0 for offset in range(8)]
        data.append({"index": index, "embedding": vector})
    return {"model": request.model, "data": data}
