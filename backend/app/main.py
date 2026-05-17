from __future__ import annotations

import logging

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from .bank import router as bank_router  # noqa: E402
from .chat import router as chat_router  # noqa: E402
from .suggestions import router as suggestions_router  # noqa: E402
from .topics import router as topics_router  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="Smart_Frontend backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(topics_router)
app.include_router(bank_router)
app.include_router(chat_router)
app.include_router(suggestions_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
