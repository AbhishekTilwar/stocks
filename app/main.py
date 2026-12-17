from app.config import get_settings
from app.firebase import initialize_firebase
from app.repository import FirestoreRepository
from app.server import create_app
from app.services import StockAnalysisService


settings = get_settings()
initialize_firebase(settings)
repository = FirestoreRepository()
service = StockAnalysisService(repository)
app = create_app(service, settings)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.port,
        proxy_headers=True,
        forwarded_allow_ips="*",
    )
