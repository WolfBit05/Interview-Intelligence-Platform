from fastapi import FastAPI
from app.api.upload import router as upload_router
from app.api.debug import router as debug_router
from app.api.query import (
    router as query_router
)

from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title = "Interview Intelligence API"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(debug_router)

app.include_router(
    upload_router
)

app.include_router(
    query_router
)

@app.get("/")
def root():
    return {
        "message": "Interview Intelligence API running"
    }
