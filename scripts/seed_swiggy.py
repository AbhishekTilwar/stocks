import json

from app.config import get_settings
from app.firebase import initialize_firebase
from app.models import StockCreate
from app.repository import FirestoreRepository
from app.services import StockAnalysisService


settings = get_settings()
initialize_firebase(settings)
repository = FirestoreRepository()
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
