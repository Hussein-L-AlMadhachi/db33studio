from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import db, handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.run_migrations()
    yield


def create_app() -> FastAPI:
    app = FastAPI(lifespan=lifespan)
    handlers.attach(app)
    return app


app = create_app()
