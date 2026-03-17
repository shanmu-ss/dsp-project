from airflow.decorators import dag, task
from datetime import datetime

@dag(
    schedule="*/1 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
)
def ingestion_dag():

    @task
    def read_data():
        pass

    @task
    def validate_data():
        pass

    @task
    def save_statistics():
        pass

    @task
    def send_alerts():
        pass

    @task
    def split_and_save_data():
        pass

    data = read_data()
    validation_result= validate_data(data)
    save_statistics(validation_result)
    send_alerts(validation_result)
    split_and_save_data(validation_result)


ingestion_dag()