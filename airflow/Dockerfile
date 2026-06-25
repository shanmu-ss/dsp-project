FROM python:3.12-slim

WORKDIR /opt/airflow

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY dags/ ./dags/


#This is a minimal Dockerfile — it installs the dependencies and copies the DAGs folder into the container.

