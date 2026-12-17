import json

from app.config import get_settings
from app.models import StockCreate
from app.repository import FirestoreRepository
from app.services import StockAnalysisService


settings = get_settings()
repository = FirestoreRepository(
    project_id=settings.firebase_project_id or None,
    credentials_json=settings.firebase_credentials_json or None,
)
service = StockAnalysisService(repository)
result = service.add_stock(
    StockCreate(
        trading_symbol="SWIGGY",
        company_name="Swiggy Limited",
        exchange="NSE",
        sector="Consumer Services",
        enabled=True,
        tags=["sample", "nse"],
        notes="Sample seed stock for end-to-end testing.",
    )
)
print(json.dumps({"stock_id": result["stock"]["stock_id"]}))
