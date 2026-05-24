import json
import boto3
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta
import logging
import os

# Set up logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize AWS clients
dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table(os.environ['WEATHER_TABLE_NAME'])

# Portland timezone
PORTLAND_TZ = ZoneInfo('America/Los_Angeles')

def handler(event, context):
    """
    Lambda function to return forecast temperature statistics for future dates
    """
    try:
        # Parse query parameters
        query_params = event.get('queryStringParameters') or {}
        start_date = query_params.get('start_date')
        end_date = query_params.get('end_date')
        
        # Default to next 7 days if no dates provided
        if not start_date or not end_date:
            start_date_obj = datetime.now(PORTLAND_TZ) + timedelta(days=1)
            end_date_obj = start_date_obj + timedelta(days=6)
            start_date = start_date_obj.strftime('%Y-%m-%d')
            end_date = end_date_obj.strftime('%Y-%m-%d')
        
        logger.info(f"Fetching forecast temperatures from {start_date} to {end_date}")
        
        # Get forecast temperature data
        forecast_temps = get_forecast_temperatures(start_date, end_date)
        
        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'start_date': start_date,
                'end_date': end_date,
                'forecast_temperatures': forecast_temps
            })
        }
        
    except Exception as e:
        logger.error(f"Error in forecast_temps handler: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({'error': str(e)})
        }

def get_forecast_temperatures(start_date, end_date):
    """
    Retrieve forecast temperature statistics for the specified date range
    """
    try:
        start_date_obj = datetime.strptime(start_date, '%Y-%m-%d')
        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d')
        
        forecast_temps = {}
        current_date = start_date_obj
        today = datetime.now(PORTLAND_TZ).date()
        
        while current_date <= end_date_obj:
            date_str = current_date.strftime('%Y-%m-%d')
            
            # Get forecast statistics for this date
            min_stats = get_forecast_statistics_for_date(date_str, 'min')
            max_stats = get_forecast_statistics_for_date(date_str, 'max')
            
            forecast_temps[date_str] = {
                'min_temperature': min_stats,
                'max_temperature': max_stats
            }
            
            # If the forecast date is in the past, add forecast vs actual comparison
            if current_date.date() < today:
                forecast_vs_actual = get_forecast_vs_actual_comparison(date_str, min_stats, max_stats)
                if forecast_vs_actual:
                    forecast_temps[date_str]['forecast_vs_actual'] = forecast_vs_actual
            
            current_date += timedelta(days=1)
        
        return forecast_temps
        
    except Exception as e:
        logger.error(f"Error getting forecast temperatures: {str(e)}")
        return {}

def get_forecast_statistics_for_date(date_str, temp_type):
    """
    Get forecast statistics (latest, average, min, max) for a specific date and temperature type
    Aggregates across all horizon entries for this date
    """
    try:
        # Try new format first (with :1:), then fall back to old format for backward compatibility
        pk_with_vendor = f'forecast:{temp_type}:1:{date_str}'
        pk_old = f'forecast:{temp_type}:{date_str}'
        
        response = table.query(
            KeyConditionExpression='PK = :pk',
            ExpressionAttributeValues={
                ':pk': pk_with_vendor
            }
        )
        
        # If no results, try old format
        if not response.get('Items'):
            response = table.query(
                KeyConditionExpression='PK = :pk',
                ExpressionAttributeValues={
                    ':pk': pk_old
                }
            )
        
        # Collect all temperatures from aggregated data
        temperatures = []
        latest_timestamp = ''
        latest_temp = None
        
        for item in response.get('Items', []):
            # Check if this is aggregated data (has average_temperature field)
            if 'average_temperature' in item:
                avg_temp = item['average_temperature']
                if avg_temp is not None:
                    # For statistics, we'll use the average from each horizon
                    # This gives us the overall distribution across horizons
                    temperatures.append(float(avg_temp))
                    
                    # Track the latest timestamp
                    timestamp = item.get('timestamp', '')
                    if timestamp > latest_timestamp:
                        latest_timestamp = timestamp
                        latest_temp = float(avg_temp)
        
        if temperatures:
            # Calculate overall statistics across all horizons
            overall_avg = sum(temperatures) / len(temperatures)
            overall_min = min(temperatures)
            overall_max = max(temperatures)
            
            return {
                'latest': latest_temp if latest_temp is not None else None,
                'average': round(overall_avg, 1) if overall_avg is not None else None,
                'minimum': float(overall_min) if overall_min is not None else None,
                'maximum': float(overall_max) if overall_max is not None else None,
                'forecast_count': len(temperatures)
            }
        
        return {
            'latest': None,
            'average': None,
            'minimum': None,
            'maximum': None,
            'forecast_count': 0
        }
        
    except Exception as e:
        logger.error(f"Error getting {temp_type} forecast statistics for {date_str}: {str(e)}")
        return {
            'latest': None,
            'average': None,
            'minimum': None,
            'maximum': None,
            'forecast_count': 0
        }

def get_forecast_vs_actual_comparison(date_str, min_stats, max_stats):
    """
    Compare forecast temperatures against actual temperatures for each day in the forecast horizon
    Returns differences for min and max temperatures (forecast - actual) for each horizon day
    """
    try:
        # Get all forecast entries to determine horizon days
        # We'll use these entries rather than the stats to determine if we have data
        forecast_entries = get_all_forecast_entries_for_date(date_str)
        if not forecast_entries:
            logger.info(f"No forecast entries found for {date_str}")
            return None
        
        horizon_comparisons = {}
        
        # For each horizon day found in the forecast data
        for horizon_days in forecast_entries.keys():
            # Skip if this horizon doesn't have both min and max data
            if 'min' not in forecast_entries[horizon_days] or 'max' not in forecast_entries[horizon_days]:
                logger.info(f"Incomplete forecast data for {date_str} horizon {horizon_days}")
                continue
            
            # Get actual temperatures for the forecasted date (date_str)
            # The forecasts are all for the same date (date_str), just made at different horizons
            actual_min = get_actual_temperature_for_date(date_str, 'min')
            actual_max = get_actual_temperature_for_date(date_str, 'max')
            
            # Skip if we don't have actual temperature data for this date
            if actual_min is None or actual_max is None:
                logger.info(f"No actual temperature data available for date {date_str} (horizon {horizon_days})")
                continue
            
            # Get forecast data for this specific horizon
            horizon_min_stats = forecast_entries[horizon_days]['min']
            horizon_max_stats = forecast_entries[horizon_days]['max']
            
            # Skip if forecast stats don't have average values
            if (horizon_min_stats.get('average') is None or 
                horizon_max_stats.get('average') is None):
                logger.info(f"Incomplete forecast stats for {date_str} horizon {horizon_days}")
                continue
            
            # Calculate differences (forecast - actual)
            min_difference = horizon_min_stats['average'] - actual_min
            max_difference = horizon_max_stats['average'] - actual_max
            
            # Calculate the date when this forecast was made
            horizon_date = get_date_for_horizon(date_str, horizon_days)
            
            horizon_comparisons[f"horizon_{horizon_days}"] = {
                'horizon_date': horizon_date,
                'min_difference': round(float(min_difference), 1),
                'max_difference': round(float(max_difference), 1),
                'actual_min': float(actual_min),
                'actual_max': float(actual_max),
                'forecast_min_avg': horizon_min_stats['average'],
                'forecast_max_avg': horizon_max_stats['average']
            }
        
        return horizon_comparisons if horizon_comparisons else None
        
    except Exception as e:
        logger.error(f"Error getting forecast vs actual comparison for {date_str}: {str(e)}")
        return None

def get_all_forecast_entries_for_date(date_str):
    """
    Get all forecast entries for a specific date, organized by horizon days
    Reads from the aggregated forecast data stored by daily_aggregation
    """
    try:
        # Query for all forecast entries for this date (both min and max)
        # Try new format first (with :1:), then fall back to old format for backward compatibility
        min_pk_with_vendor = f'forecast:min:1:{date_str}'
        min_pk_old = f'forecast:min:{date_str}'
        max_pk_with_vendor = f'forecast:max:1:{date_str}'
        max_pk_old = f'forecast:max:{date_str}'
        
        min_response = table.query(
            KeyConditionExpression='PK = :pk',
            ExpressionAttributeValues={
                ':pk': min_pk_with_vendor
            }
        )
        
        # If no results, try old format
        if not min_response.get('Items'):
            min_response = table.query(
                KeyConditionExpression='PK = :pk',
                ExpressionAttributeValues={
                    ':pk': min_pk_old
                }
            )
        
        max_response = table.query(
            KeyConditionExpression='PK = :pk',
            ExpressionAttributeValues={
                ':pk': max_pk_with_vendor
            }
        )
        
        # If no results, try old format
        if not max_response.get('Items'):
            max_response = table.query(
                KeyConditionExpression='PK = :pk',
                ExpressionAttributeValues={
                    ':pk': max_pk_old
                }
            )
        
        # Organize by horizon days from the aggregated data
        result = {}
        
        # Process min temperature entries
        for item in min_response.get('Items', []):
            # Skip raw hourly data (SK starts with "hour:")
            sk = item.get('SK', '')
            if sk.startswith('hour:'):
                continue
            
            # Get horizon_days from the SK field
            # Handle both formats: "1" and "horizon:1"
            horizon_days_str = sk
            if ':' in horizon_days_str:
                # Extract number from "horizon:1" format
                horizon_days_str = horizon_days_str.split(':')[-1]
            
            try:
                horizon_days = int(horizon_days_str)
            except ValueError:
                continue
                
            if 'average_temperature' in item:
                if horizon_days not in result:
                    result[horizon_days] = {}
                result[horizon_days]['min'] = {
                    'average': float(item['average_temperature']),
                    'minimum': float(item['minimum_temperature']),
                    'maximum': float(item['maximum_temperature']),
                    'forecast_count': 0  # Not stored in aggregated data
                }
        
        # Process max temperature entries
        for item in max_response.get('Items', []):
            # Skip raw hourly data (SK starts with "hour:")
            sk = item.get('SK', '')
            if sk.startswith('hour:'):
                continue
            
            # Get horizon_days from the SK field
            # Handle both formats: "1" and "horizon:1"
            horizon_days_str = sk
            if ':' in horizon_days_str:
                # Extract number from "horizon:1" format
                horizon_days_str = horizon_days_str.split(':')[-1]
            
            try:
                horizon_days = int(horizon_days_str)
            except ValueError:
                continue
                
            if 'average_temperature' in item:
                if horizon_days not in result:
                    result[horizon_days] = {}
                result[horizon_days]['max'] = {
                    'average': float(item['average_temperature']),
                    'minimum': float(item['minimum_temperature']),
                    'maximum': float(item['maximum_temperature']),
                    'forecast_count': 0  # Not stored in aggregated data
                }
        
        # Only return horizons that have both min and max data
        return {k: v for k, v in result.items() if 'min' in v and 'max' in v}
        
    except Exception as e:
        logger.error(f"Error getting all forecast entries for {date_str}: {str(e)}")
        return {}

def calculate_horizon_days(forecast_date_str, timestamp):
    """
    Calculate horizon days based on when the forecast was made vs the forecast date
    """
    try:
        forecast_date = datetime.strptime(forecast_date_str, '%Y-%m-%d')
        forecast_made_date = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        
        # Calculate days between forecast made and forecast date
        horizon_days = (forecast_date - forecast_made_date.date()).days
        
        # Ensure positive horizon days
        return max(1, horizon_days)
        
    except Exception as e:
        logger.error(f"Error calculating horizon days: {str(e)}")
        return 1  # Default to 1 day horizon

def calculate_forecast_stats(forecast_items):
    """
    Calculate statistics for a list of forecast items
    """
    try:
        temperatures = [item.get('temperature') for item in forecast_items if item.get('temperature') is not None]
        
        if not temperatures:
            return None
        
        # Calculate statistics
        latest_temp = max(forecast_items, key=lambda x: x.get('timestamp', '')).get('temperature')
        avg_temp = sum(temperatures) / len(temperatures)
        min_temp = min(temperatures)
        max_temp = max(temperatures)
        
        return {
            'latest': float(latest_temp) if latest_temp is not None else None,
            'average': round(float(avg_temp), 1) if avg_temp is not None else None,
            'minimum': float(min_temp) if min_temp is not None else None,
            'maximum': float(max_temp) if max_temp is not None else None,
            'forecast_count': len(temperatures)
        }
        
    except Exception as e:
        logger.error(f"Error calculating forecast stats: {str(e)}")
        return None

def get_date_for_horizon(forecast_date_str, horizon_days):
    """
    Get the actual date that corresponds to a specific horizon
    For a forecast_date and horizon_days, this returns the date when that forecast was made
    """
    try:
        # forecast_date_str is the date being forecasted (e.g., "2024-01-01")
        # horizon_days is how many days ahead the forecast was made (e.g., 1)
        # We want to return the date when the forecast was made (e.g., "2023-12-31")
        forecast_date = datetime.strptime(forecast_date_str, '%Y-%m-%d')
        horizon_date = forecast_date - timedelta(days=horizon_days)
        return horizon_date.strftime('%Y-%m-%d')
        
    except Exception as e:
        logger.error(f"Error getting date for horizon: {str(e)}")
        return forecast_date_str

def get_actual_temperature_for_date(date_str, temp_type):
    """
    Get the actual min or max temperature for a specific date from aggregated data
    """
    try:
        # Query for the aggregated data for this date
        response = table.query(
            KeyConditionExpression='PK = :pk',
            ExpressionAttributeValues={
                ':pk': f'actual:{date_str}'
            }
        )
        
        if response['Items']:
            # Find the aggregation record
            aggregation_item = None
            for item in response['Items']:
                if item.get('SK') == 'aggregation':
                    aggregation_item = item
                    break
            
            if aggregation_item:
                # Return the appropriate temperature field, converting Decimal to float
                if temp_type == 'min':
                    temp_value = aggregation_item.get('minimum_temperature')
                    return float(temp_value) if temp_value is not None else None
                elif temp_type == 'max':
                    temp_value = aggregation_item.get('maximum_temperature')
                    return float(temp_value) if temp_value is not None else None
        
        return None
        
    except Exception as e:
        logger.error(f"Error getting {temp_type} temperature for {date_str}: {str(e)}")
        return None

