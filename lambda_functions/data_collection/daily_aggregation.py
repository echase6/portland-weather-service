import json
import boto3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import logging
import os
from decimal import Decimal
from boto3.dynamodb.conditions import Attr

# Set up logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize AWS clients
dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table(os.environ['WEATHER_TABLE_NAME'])

# Portland timezone
PORTLAND_TZ = ZoneInfo('America/Los_Angeles')

def _to_decimal_1dp(value):
    """
    Convert a numeric value to Decimal with 1 decimal place.
    """
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal('0.1'))

def handler(event, context):
    """
    Lambda function to calculate daily min/max temperatures from hourly data
    and store aggregated results with PK format: "actual:{date}"
    """
    try:
        # Calculate the previous day (since this runs at 12:30 AM, we want yesterday's data)
        portland_now = datetime.now(PORTLAND_TZ)
        previous_day = portland_now - timedelta(days=1)
        target_date = previous_day.strftime('%Y-%m-%d')
        
        logger.info(f"Calculating daily aggregation for {target_date}")
        
        # Get all hourly temperature data for the previous day
        hourly_temps = get_hourly_temperatures(target_date)
        
        if not hourly_temps:
            logger.warning(f"No hourly temperature data found for {target_date}")
            return {
                'statusCode': 200,
                'body': json.dumps({
                    'message': f'No data found for {target_date}',
                    'date': target_date
                })
            }
        
        # Calculate min and max temperatures
        min_temp = min(hourly_temps)
        max_temp = max(hourly_temps)
        
        logger.info(f"Calculated for {target_date}: min={min_temp}°F, max={max_temp}°F")
        
        # Store the aggregated data
        store_daily_aggregation(target_date, min_temp, max_temp)

        # Also aggregate yesterday's forecast revisions into horizon-based stats
        aggregate_forecast_revisions_for_day(target_date)
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Daily aggregation completed successfully',
                'date': target_date,
                'min_temperature': float(min_temp),
                'max_temperature': float(max_temp),
                'data_points': len(hourly_temps),
                'timestamp': portland_now.isoformat()
            })
        }
        
    except Exception as e:
        logger.error(f"Error in daily aggregation: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }

def get_hourly_temperatures(date):
    """
    Retrieve all hourly temperature readings for a specific date
    """
    try:
        # Query for all hourly data for the specified date
        response = table.query(
            KeyConditionExpression='PK = :pk',
            ExpressionAttributeValues={
                ':pk': f'current:{date}'
            }
        )
        
        temperatures = []
        for item in response['Items']:
            temp = item.get('temperature')
            if temp is not None:
                # Convert Decimal to float for processing
                temperatures.append(float(temp))
        
        logger.info(f"Found {len(temperatures)} temperature readings for {date}")
        return temperatures
        
    except Exception as e:
        logger.error(f"Error retrieving hourly temperatures for {date}: {str(e)}")
        return []

def store_daily_aggregation(date, min_temp, max_temp):
    """
    Store the daily min/max temperature aggregation
    """
    try:
        # Store with PK format: "actual:{date}" and SK: "aggregation"
        item = {
            'PK': f'actual:{date}',
            'SK': 'aggregation',
            'minimum_temperature': _to_decimal_1dp(min_temp),
            'maximum_temperature': _to_decimal_1dp(max_temp),
            'timestamp': datetime.now(PORTLAND_TZ).isoformat(),
            'ttl': int((datetime.now() + timedelta(days=365)).timestamp())  # Keep for 1 year
        }
        
        table.put_item(Item=item)
        logger.info(f"Stored daily aggregation for {date}: min={min_temp}°F, max={max_temp}°F")
        
    except Exception as e:
        logger.error(f"Error storing daily aggregation for {date}: {str(e)}")
        raise

def aggregate_forecast_revisions_for_day(actual_date_str):
    """
    Aggregate all hourly forecast entries from the previous day (actual_date_str)
    into horizon-based min/avg/max statistics for both min and max temperatures.

    Writes items with:
      - PK:  "forecast:{min|max}:{actual_date}"
      - SK:  "{horizon_days}" (1..7)
      - Attributes: minimum_temperature, average_temperature, maximum_temperature, forecast_date, horizon_days
    """
    try:
        actual_date_obj = datetime.strptime(actual_date_str, '%Y-%m-%d')

        # Try a generous window (up to 14 days ahead) and only persist when data exists
        for horizon_days in range(1, 15):
            forecast_date_str = (actual_date_obj + timedelta(days=horizon_days)).strftime('%Y-%m-%d')

            for temp_type in ['min', 'max']:
                # Query all forecast entries for this forecast date, filter to those written yesterday
                # Note: For now, we're only querying vendor 1 (OpenWeather), but the PK format includes vendor number
                response = table.query(
                    KeyConditionExpression='PK = :pk',
                    ExpressionAttributeValues={
                        ':pk': f'forecast:{temp_type}:1:{forecast_date_str}'
                    },
                    FilterExpression=Attr('timestamp').begins_with(actual_date_str)
                )

                temperatures = []
                for item in response.get('Items', []):
                    temp = item.get('temperature')
                    if temp is not None:
                        temperatures.append(float(temp))

                if not temperatures:
                    logger.info(
                        f"No forecast {temp_type} entries on {actual_date_str} for horizon {horizon_days} (forecast {forecast_date_str})"
                    )
                    continue

                min_temp = min(temperatures)
                max_temp = max(temperatures)
                avg_temp = sum(temperatures) / len(temperatures)

                item = {
                    'PK': f'forecast:{temp_type}:1:{forecast_date_str}',  # Store by forecast date, not actual date
                    'SK': str(horizon_days),
                    'forecast_date': forecast_date_str,
                    'horizon_days': horizon_days,
                    'minimum_temperature': _to_decimal_1dp(min_temp),
                    'average_temperature': _to_decimal_1dp(avg_temp),
                    'maximum_temperature': _to_decimal_1dp(max_temp),
                    'timestamp': datetime.now(PORTLAND_TZ).isoformat(),
                    'ttl': int((datetime.now() + timedelta(days=365)).timestamp())
                }

                table.put_item(Item=item)
                logger.info(
                    f"Stored forecast aggregation {temp_type} for {actual_date_str} horizon {horizon_days}: "
                    f"min={min_temp} avg={avg_temp:.1f} max={max_temp}"
                )
    except Exception as e:
        logger.error(f"Error aggregating forecast revisions for {actual_date_str}: {str(e)}")
        raise
