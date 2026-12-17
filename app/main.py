from app.config import get_settings
from app.repository import FirestoreRepository
from app.server import create_app
from app.services import StockAnalysisService


settings = get_settings()
repository = FirestoreRepository(
    project_id=settings.firebase_project_id or None,
    credentials_json=settings.firebase_credentials_json or None,
)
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
