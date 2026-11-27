from fastapi import FastAPI

from prefactura.api.azure_mca.router import router as azure_mca_router
from prefactura.api.azure_pf.router import router as azure_pf_router
from prefactura.api.huawei_tfc.router import router as huawei_tfc_router

app = FastAPI(title="Billing OPF API")
app.include_router(azure_pf_router, prefix="/api/v1", tags=["Prefactura Azure"])
app.include_router(azure_mca_router, prefix="/api/v1", tags=["Prefactura Azure MCA"])
app.include_router(huawei_tfc_router, prefix="/api/v1")
