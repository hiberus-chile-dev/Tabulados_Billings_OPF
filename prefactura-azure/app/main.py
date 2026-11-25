from fastapi import FastAPI
from app.api.endpoints import router

app = FastAPI(title="Prefactura Azure Microservice")

app.include_router(router, prefix="/api/v1")