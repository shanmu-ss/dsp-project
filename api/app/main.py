import sqlalchemy
from fastapi import FastAPI
from app.routes import predict, health
 
app = FastAPI(title="ML Model Service",)


 
 
app.include_router(predict.router, tags=["Predictions"])
app.include_router(health.router, tags=["Health"])