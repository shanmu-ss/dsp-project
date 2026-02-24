import streamlit as st
import requests

# The URL where your FastAPI container or local server is running
BASE_URL = "http://localhost:8000"

st.title("FastAPI & Streamlit Integration")

# --- Section 1: Test Root Endpoint ---
st.header("Test Root")
if st.button("Say Hello"):
    response = requests.get(f"{BASE_URL}/")
    if response.status_status == 200:
        st.success(response.json().get("Hello"))
    else:
        st.error("Failed to connect to API")

st.divider()

# --- Section 2: Test Item Endpoint ---
st.header("Fetch Item Data")

with st.form("item_form"):
    item_id = st.number_input("Enter Item ID", min_value=1, step=1)
    query_param = st.text_input("Query String (Optional)", value="")
    submit = st.form_submit_button("Get Item")

if submit:
    # Construct URL with optional query parameter
    url = f"{BASE_URL}/items/{item_id}"
    params = {"q": query_param} if query_param else {}
    
    response = requests.get(url, params=params)
    
    if response.status_code == 200:
        data = response.json()
        st.json(data) # Displays the raw JSON nicely
        st.write(f"**Item ID recovered:** {data['item_id']}")
    else:
        st.error(f"Error: {response.status_code}")