# dsp-project.

### Prerequisites

- Git
- python libraries
- Docker
- Docker Compose

## Project Structure

```
dsp-project/
├── api/
│   ├── Dockerfile
│   ├── main.py
│   └── requirements.txt
├── streamlit/
│   ├── Dockerfile
│   ├── app.py
│   └── requirements.txt
├── docker-compose-dev.yml
├── .env.dev
├── sample_data.csv
└── README.md
```

### Environment

- Need to create a .env.dev file in the root directory
- The .env.dev file should contain the following variables:

```Text
# Database Configuration
DB_HOST
DB_NAME
DB_USER
DB_PASSWORDs
DB_PORT

# API Configuration
API_PORT

# Streamlit Configuration
STREAMLIT_PORT
```

```bash
.env.dev
```

> Secret will be shared over email/teams

### To run the project locally

```bash
docker compose -f docker-compose-dev.yml --env-file .env.dev up --build
new ==
docker compose -f docker-compose-dev.yml --env-file .env up --build

docker compose -f docker-compose-dev.yml logs airflow-webserver
```

### To stop the project

- -v removes the volume

```bash
docker-compose -f docker-compose-dev.yml down -v
```

### To view the logs

```bash
docker-compose -f docker-compose-dev.yml logs
```

### git cheetsheet

```bash

# To add the changes to the staging area
git add .

# To check the status of the changes
git status

# To check the diff of the changes
git diff

# To check the logs of the last commit
git log

# To create a new branch
git checkout -b <branch-name>

# To switch to an existing branch
git checkout <branch-name>

# To pull the latest changes from remote
git pull origin <branch-name>

# To commit the changes
git commit -m "<commit-message>"

# To push a new branch to remote
git push --set-upstream origin <branch-name>
```

# unpause dag

```
docker exec airflow_scheduler airflow dags unpause ingestion_dag
```

# generating credentials for airflow

````
docker exec airflow_webserver cat /opt/airflow/simple_auth_manager_passwords.json.generated
```
````
