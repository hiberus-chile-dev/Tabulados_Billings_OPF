from fastapi import APIRouter

from prefactura.servicios.azure_mca.procesamiento import process_mca

router = APIRouter(prefix="/mca", tags=["Prefactura Azure MCA"])


@router.post("/process")
async def process_mca_endpoint():
    return process_mca()
