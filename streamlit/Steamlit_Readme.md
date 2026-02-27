# 🔮 Streamlit Web Application

This is the **frontend interface** of our Data Science in Production project.

It allows users to:

- Upload a **CSV file for batch predictions**
- Make **single predictions** using a form
- View **past predictions**
- Monitor API system health

⚠️ The webapp does NOT load the ML model directly and does NOT connect to the database.
All communication goes through the FastAPI model service.

---

# 🏗 Current Setup

There is a folder called `heart-disease`. It contains a `train` and `test` csv file. 

While we haven't concluded on our dataset, I have included it to enable visual test for now.

You will also notice some blocks of code that have been wrapped with comments
```bash
# ==============To be removed =================
code block
# ==============To be removed =================
```
These will all be removed once the project is completed. It has been added to simulate the visual expectation of what one can expect when the database and API has been setup

# TO NOTE
The webpage is still undergoing changes for now, and everything will be added to this documentation as it is done

---

# 🏗 Architecture Role

This service:

- Sends prediction requests to the FastAPI service
- Displays results returned from the API
- Retrieves past predictions via API
- Performs API health checks

It does NOT:
- Load ML models
- Perform inference locally
- Connect directly to PostgreSQL

This ensures proper separation of concerns.

---

# 🧪 Running Locally (Development Mode)

## Activate Python Environment

Make sure you're using Python 3.12 (project requirement).

If using conda:

```bash
cd streamlit

conda activate ml

pip install -r requirements.txt

streamlit run app.py
```

When this is done, open http://localhost:8501 on your browser


## Install Watchdog for Faster Reload (Optional)
```bash
pip install watchdog
```
Streamlit recommends installing watchdog for better performance and faster hot reload.

