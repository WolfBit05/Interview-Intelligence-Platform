from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.vectorstore.qdrant_store import (
    initialize_qdrant,
    close_qdrant
)

from app.api.upload import router as upload_router
from app.api.debug import router as debug_router
from app.api.query import router as query_router

from fastapi.middleware.cors import CORSMiddleware

from app.database.database import initialize_database

@asynccontextmanager
async def lifespan(app: FastAPI):

    # Initialize SQLite document registry.
    initialize_database()

    # Initialize Qdrant vector database.
    initialize_qdrant()

    yield

    close_qdrant()


app = FastAPI(
    title="Interview Intelligence API",
    lifespan=lifespan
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
