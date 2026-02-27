import time
from contextlib import asynccontextmanager
from fastapi import FastAPI
from sqlalchemy import text
from app.database.session import engine
from app.database.models import Base
from app.model_loader import model_manager
from app.routes import predict, health



@asynccontextmanager
async def lifespan(app: FastAPI):
    # simulating waiting for postgres to be ready
    for i in range(10):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            print("Database is ready")
            break
        except Exception:
            print(f"⏳ Waiting for database... ({i+1}/10)")
            time.sleep(2)
    else:
        print("❌ Could not connect to database")

    # Create tables
    Base.metadata.create_all(bind=engine)
    print("Tables created")

    # Load model
    model_manager.load_from_file()
    print("Model loaded")

    yield

    print("Shutting down")


app = FastAPI(
    title="ML Model Service",
    lifespan=lifespan,
)

app.include_router(predict.router, tags=["Predictions"])
app.include_router(health.router, tags=["Health"])