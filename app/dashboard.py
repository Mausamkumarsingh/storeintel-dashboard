import streamlit as st
import requests
import pandas as pd
from datetime import datetime, timedelta
import os
import json

API_URL = os.environ.get("API_URL", "http://localhost:8000")

st.set_page_config(
    page_title="Store Intelligence Dashboard",
    page_icon="🛍️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom premium styling
st.markdown("""
<style>
    .main {
        background-color: #0f1116;
        color: #ffffff;
    }
    .metric-card {
        background: linear-gradient(135deg, #1e222b 0%, #11141a 100%);
        border: 1px solid #2e3440;
        border-radius: 12px;
        padding: 20px;
        box-shadow: 0 4px 6px rgba(0, 0, 0, 0.3);
        margin-bottom: 20px;
    }
    .metric-title {
        font-size: 14px;
        color: #88c0d0;
        text-transform: uppercase;
        font-weight: 600;
        letter-spacing: 0.5px;
    }
    .metric-value {
        font-size: 32px;
        font-weight: bold;
        color: #eceff4;
        margin-top: 5px;
    }
    .metric-subtitle {
        font-size: 12px;
        color: #4c566a;
        margin-top: 5px;
    }
    h1, h2, h3 {
        color: #88c0d0 !important;
        font-family: 'Outfit', sans-serif;
    }
</style>
""", unsafe_allow_html=True)

st.title("🛍️ Store Intelligence Dashboard")
st.subheader("Real-time Retail Store Visitor Analytics & Insights")

# Sidebar Configuration
st.sidebar.header("Settings")
store_id = st.sidebar.text_input("Store ID", "store_A")

# Date range selection
today = datetime.now()
start_date = st.sidebar.date_input("Start Date", today - timedelta(days=7))
end_date = st.sidebar.date_input("End Date", today)

refresh_btn = st.sidebar.button("🔄 Refresh Data")

# Build query params
start_time_iso = f"{start_date}T00:00:00Z"
end_time_iso = f"{end_date}T23:59:59Z"
params = {"start_time": start_time_iso, "end_time": end_time_iso}

# Fetch data helpers
def get_data(endpoint):
    try:
        url = f"{API_URL}/stores/{store_id}/{endpoint}"
        r = requests.get(url, params=params, timeout=5)
        if r.status_code == 200:
            return r.json()
    except Exception as e:
        st.sidebar.error(f"Error fetching {endpoint}: {e}")
    return None

metrics_data = get_data("metrics")
funnel_data = get_data("funnel")
heatmap_data = get_data("heatmap")
anomalies_data = get_data("anomalies")

# Render metrics summary cards
if metrics_data:
    cols = st.columns(4)
    
    with cols[0]:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">Conversion Rate</div>
            <div class="metric-value">{metrics_data.get('conversion_rate', 0.0) * 100:.1f}%</div>
            <div class="metric-subtitle">Completed Transactions / Visitors</div>
        </div>
        """, unsafe_allow_html=True)
        
    with cols[1]:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">Avg Dwell Time</div>
            <div class="metric-value">{metrics_data.get('average_dwell_time_seconds', 0.0) / 60.0:.1f} min</div>
            <div class="metric-subtitle">Average customer visit duration</div>
        </div>
        """, unsafe_allow_html=True)
        
    with cols[2]:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">Queue Depth</div>
            <div class="metric-value">{metrics_data.get('current_queue_depth', 0)}</div>
            <div class="metric-subtitle">Customers currently at checkout</div>
        </div>
        """, unsafe_allow_html=True)
        
    with cols[3]:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">Queue Abandonment</div>
            <div class="metric-value">{metrics_data.get('queue_abandonment_rate', 0.0) * 100:.1f}%</div>
            <div class="metric-subtitle">Joined queue but left without purchase</div>
        </div>
        """, unsafe_allow_html=True)

# Layout: Funnel and Heatmap
col_left, col_right = st.columns([1, 1])

with col_left:
    st.subheader("🌪️ Conversion Funnel")
    if funnel_data and "stages" in funnel_data:
        stages = funnel_data["stages"]
        df_funnel = pd.DataFrame({
            "Stage": [k.split("_")[1].title() for k in stages.keys()],
            "Unique Visitors": list(stages.values())
        })
        st.bar_chart(df_funnel.set_index("Stage"))
    else:
        st.info("No funnel data available for selected store/period.")

with col_right:
    st.subheader("🔥 Zone Heatmap Density")
    if heatmap_data and "heatmap" in heatmap_data:
        heatmap_list = heatmap_data["heatmap"]
        conf = heatmap_data.get("data_confidence", False)
        
        st.markdown(f"**Data Confidence Marker**: {'✅ High Confidence' if conf else '⚠️ Insufficient Data (Low Sample Size)'}")
        
        if heatmap_list:
            df_heat = pd.DataFrame(heatmap_list)
            df_heat.columns = ["Zone", "Visits", "Avg Dwell (sec)"]
            st.dataframe(df_heat, use_container_width=True)
        else:
            st.info("No zone movements detected in this period.")
    else:
        st.info("No heatmap data available.")

# Anomalies Section
st.subheader("🚨 Anomaly Alerts")
if anomalies_data:
    df_anom = pd.DataFrame(anomalies_data)
    if not df_anom.empty:
        st.warning(f"Detected {len(df_anom)} operational anomalies in the selected period:")
        st.dataframe(df_anom, use_container_width=True)
    else:
        st.success("No anomalies detected in the selected period.")
else:
    st.success("No anomalies detected in the selected period.")
