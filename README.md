# Portland Weather Service

A serverless weather service that collects hourly weather data from the OpenWeather One Call API 3.0 for Portland, Oregon, and provides REST APIs to access actual and forecast temperature data.

## Architecture

- **Data Collection**: Lambda function triggered hourly by EventBridge to fetch weather data from OpenWeather API
- **Storage**: DynamoDB table storing current and forecast temperatures with composite keys
- **APIs**: Two REST endpoints for accessing actual and forecast temperature data with API key authentication
- **Infrastructure**: AWS CDK for infrastructure as code

## Features

- Hourly collection of current temperature and 7-day forecast from OpenWeather One Call API 3.0
- Storage of actual min/max temperatures for each date
- Storage of forecast temperature statistics (latest, average, min, max)
- Forecast accuracy analysis comparing predictions against actual temperatures
- REST APIs for querying historical and forecast data with API key authentication
- Portland, Oregon timezone handling
- Automatic data expiration (30 days TTL)
- Rate limiting and usage quotas

## Prerequisites

- AWS CLI configured with appropriate permissions
- Python 3.11+
- AWS CDK v2
- OpenWeather API key

## Setup

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Store OpenWeather API key in AWS Systems Manager Parameter Store**:
   ```bash
   aws ssm put-parameter \
     --name "/portland-weather/openweather-api-key" \
     --value "YOUR_OPENWEATHER_API_KEY" \
     --type "SecureString"
   ```

3. **Deploy the stack**:
   ```bash
   cdk deploy
   ```

4. **Get your API key**:
   ```bash
   python get_api_key.py
   ```

## API Usage

### Authentication

All API endpoints require an API key. Include the API key in the `x-api-key` header:

```bash
curl -H "x-api-key: YOUR_API_KEY" https://your-api-gateway-url/actual
```

### Endpoints

#### Get Actual Temperatures
```
GET /actual?start_date=2024-01-01&end_date=2024-01-07
```

Returns actual min/max temperatures for the specified date range. If no dates are provided, returns data for the last 7 days.

**Response**:
```json
{
  "start_date": "2024-01-01",
  "end_date": "2024-01-07",
  "actual_temperatures": {
    "2024-01-01": {
      "min_temperature": 32.1,
      "max_temperature": 45.3
    },
    "2024-01-02": {
      "min_temperature": 28.7,
      "max_temperature": 42.1
    }
  }
}
```

#### Get Forecast Temperatures
```
GET /forecast?start_date=2024-01-08&end_date=2024-01-14
```

Returns forecast temperature statistics for the specified date range. If no dates are provided, returns data for the next 7 days.

**For Future Dates** (forecast only):
```json
{
  "start_date": "2024-01-08",
  "end_date": "2024-01-14",
  "forecast_temperatures": {
    "2024-01-08": {
      "min_temperature": {
        "latest": 35.2,
        "average": 34.8,
        "minimum": 32.1,
        "maximum": 37.5,
        "forecast_count": 24
      },
      "max_temperature": {
        "latest": 48.3,
        "average": 47.9,
        "minimum": 45.2,
        "maximum": 51.1,
        "forecast_count": 24
      }
    }
  }
}
```

**For Past Dates** (includes forecast vs actual accuracy analysis):
```json
{
  "start_date": "2024-01-01",
  "end_date": "2024-01-03",
  "forecast_temperatures": {
    "2024-01-01": {
      "min_temperature": {
        "latest": 35.2,
        "average": 34.8,
        "minimum": 32.1,
        "maximum": 37.5,
        "forecast_count": 24
      },
      "max_temperature": {
        "latest": 48.3,
        "average": 47.9,
        "minimum": 45.2,
        "maximum": 51.1,
        "forecast_count": 24
      },
      "forecast_vs_actual": {
        "horizon_1": {
          "horizon_date": "2023-12-31",
          "min_difference": 2.3,
          "max_difference": -1.8,
          "actual_min": 32.5,
          "actual_max": 49.7,
          "forecast_min_avg": 34.8,
          "forecast_max_avg": 47.9
        },
        "horizon_2": {
          "horizon_date": "2023-12-30",
          "min_difference": 1.8,
          "max_difference": -2.1,
          "actual_min": 32.5,
          "actual_max": 49.7,
          "forecast_min_avg": 34.3,
          "forecast_max_avg": 47.6
        },
        "horizon_3": {
          "horizon_date": "2023-12-29",
          "min_difference": 0.9,
          "max_difference": -3.2,
          "actual_min": 32.5,
          "actual_max": 49.7,
          "forecast_min_avg": 33.4,
          "forecast_max_avg": 46.5
        }
      }
    }
  }
}
```

### Forecast vs Actual Analysis

When querying forecast data for **past dates**, the API automatically includes forecast accuracy analysis:

- **`forecast_vs_actual`**: Only included for dates that have already occurred
- **`horizon_X`**: Shows forecast accuracy for different lead times (X days ahead)
- **`horizon_date`**: The date when the forecast was originally made
- **`min_difference`/`max_difference`**: Forecast average - actual temperature (positive = forecast was higher)
- **`actual_min`/`actual_max`**: The actual recorded temperatures
- **`forecast_min_avg`/`forecast_max_avg`**: The forecast average temperatures

This analysis helps evaluate forecast model performance across different prediction horizons.

#### Example Use Cases

1. **Forecast Accuracy Assessment**: Query past dates to see how accurate forecasts were at different lead times
2. **Model Performance Tracking**: Monitor forecast accuracy trends over time
3. **Confidence Interval Optimization**: Use historical accuracy data to set appropriate confidence bounds
4. **Lead Time Analysis**: Understand which forecast horizons are most reliable

**Example API calls for accuracy analysis**:
```bash
# Get forecast accuracy for yesterday
GET /forecast?start_date=2024-01-14&end_date=2024-01-14

# Get forecast accuracy for last week
GET /forecast?start_date=2024-01-08&end_date=2024-01-14
```

#### Get Aggregated Forecast Accuracy
```
GET /forecast-accuracy?start_date=2024-01-01&end_date=2024-01-31
```

Returns aggregated forecast accuracy statistics across a date range, organized by horizon day. If no dates are provided, returns data for the last 30 days.

**Response**:
```json
{
  "start_date": "2024-01-01",
  "end_date": "2024-01-31",
  "accuracy_statistics": {
    "horizon_1": {
      "horizon_days": 1,
      "min_temperature": {
        "average": 1.2,
        "median": 1.0,
        "percentile_10": -2.5,
        "percentile_90": 4.8,
        "minimum": -5.2,
        "maximum": 8.1
      },
      "max_temperature": {
        "average": -0.8,
        "median": -1.0,
        "percentile_10": -4.2,
        "percentile_90": 2.5,
        "minimum": -7.1,
        "maximum": 5.3
      },
      "sample_count": 31
    },
    "horizon_2": {
      ...
    }
  }
}
```

**Statistics Explained**:
- **average**: Mean signed error (forecast - actual) across all dates
- **median**: 50th percentile error
- **percentile_10/percentile_90**: Lower and upper bounds of the 10-90% accuracy band
- **minimum/maximum**: Extreme error values observed
- **sample_count**: Number of dates included in the aggregation

### Rate Limits

- **Rate Limit**: 4 requests per minute
- **Burst Limit**: 8 requests
- **Daily Quota**: 100 requests per day

## Data Structure

### DynamoDB Table Schema

The weather data is stored in a DynamoDB table with the following structure:

- **Partition Key (PK)**: Composite key indicating data type and date
  - `current:{date}` - Current temperature data
  - `forecast:max:{date}` - Forecast maximum temperature
  - `forecast:min:{date}` - Forecast minimum temperature
- **Sort Key (SK)**: Hour within the day ("00".."23")
- **TTL**: 30 days from creation

### Data Collection

The data collection Lambda function runs hourly and:
1. Fetches current weather and 7-day forecast from OpenWeather One Call API 3.0
2. Stores current temperature data
3. Stores forecast min/max temperatures for each day
4. All data includes timestamp and 30-day TTL

### Forecast Accuracy Analysis

The system automatically tracks forecast accuracy by:
1. Storing forecast data with timestamps to track when predictions were made
2. Comparing forecast averages against actual temperatures for past dates
3. Calculating accuracy metrics across different forecast horizons (1-day, 2-day, 3-day ahead)
4. Providing comprehensive accuracy analysis in API responses for historical data

## Security

- API endpoints are protected with API key authentication
- OpenWeather API key is stored securely in AWS Systems Manager Parameter Store
- Rate limiting and usage quotas prevent abuse
- CORS is enabled for web applications

## Monitoring

- CloudWatch logs for all Lambda functions
- API Gateway access logs
- DynamoDB metrics and alarms

## Cleanup

To remove all resources:
```bash
cdk destroy
```

## Forecast Accuracy Dashboard

A web dashboard is provided to visualize forecast accuracy trends. The dashboard displays:
- Average signed error by horizon day (separate lines for min and max temperatures)
- 10-90% percentile accuracy bands (shaded regions)
- Interactive charts using Plotly.js

**Usage**:
1. Deploy the stack (includes the new `/forecast-accuracy` endpoint)
2. Open `forecast_accuracy_dashboard.html` in a web browser
3. Enter your API key and API Gateway base URL
4. Select a date range and click "Load Accuracy Data"

The dashboard shows how forecast accuracy changes as the prediction horizon increases, helping identify which forecast lead times are most reliable.

## Cost Optimization

- DynamoDB on-demand billing
- Lambda functions with appropriate timeouts
- 30-day TTL on all data to prevent storage bloat
- Efficient API Gateway usage with rate limiting
