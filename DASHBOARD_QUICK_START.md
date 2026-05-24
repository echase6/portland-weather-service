# Quick Start Guide: Forecast Accuracy Dashboard

## Step 1: Open the Dashboard

The dashboard file is located at:
```
C:\Users\echas\portland-weather-service\forecast_accuracy_dashboard.html
```

**Easiest way to open it:**
1. Open File Explorer
2. Go to: `C:\Users\echas\portland-weather-service`
3. Find the file `forecast_accuracy_dashboard.html`
4. Double-click it (or right-click → Open with → Chrome)

The dashboard will open in your browser.

## Step 2: Enter Your Credentials

When the page loads, you'll see a form with 4 input fields. You only need to fill in **2 of them**:

### Field 1: API Key
- **Label:** "API Key"
- **Value to paste:** Your API Gateway key (run `python get_api_key.py` after deploy, or copy from the AWS console)
- **Tip:** The field shows dots (●●●●) when you type - this is normal for security

### Field 2: API Base URL
- **Label:** "API Base URL"  
- **Value to paste:** Your API Gateway base URL from CDK deploy output (e.g. `https://YOUR_API_ID.execute-api.us-west-2.amazonaws.com/prod`)
- **Tip:** Make sure to include `https://` at the start

### Optional Fields:
- **Start Date:** Leave as default (30 days ago) or pick a different date
- **End Date:** Leave as default (yesterday) or pick a different date
  - ⚠️ Important: End date must be in the past (you need actual temperature data)

## Step 3: Load the Data

1. Click the button: **"📊 Load Accuracy Data"**
2. Wait a few seconds (the button will show "⏳ Loading...")
3. A chart should appear showing forecast accuracy trends

## Troubleshooting

**If you see an error:**
- Make sure you copied the API key and URL exactly (no extra spaces)
- Make sure your end date is in the past (not today or future)
- Make sure you've deployed the updated stack with the `/forecast-accuracy` endpoint
- Check that you have historical data (past dates with actual temperatures)

**The dashboard saves your API URL** - next time you open it, you'll only need to enter the API key again.

