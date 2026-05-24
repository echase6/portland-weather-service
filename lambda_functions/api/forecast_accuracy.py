import json
import boto3
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta
import logging
import os
import statistics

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
    Lambda function to return aggregated forecast accuracy statistics across a date range
    Aggregates by horizon day with average, median, and percentile bands (10th, 90th)
    """
    try:
        # Parse query parameters
        query_params = event.get('queryStringParameters') or {}
        start_date = query_params.get('start_date')
        end_date = query_params.get('end_date')
        
        # Default to last 30 days if no dates provided
        if not start_date or not end_date:
            end_date_obj = datetime.now(PORTLAND_TZ) - timedelta(days=1)  # Yesterday (need actual data)
            start_date_obj = end_date_obj - timedelta(days=29)  # 30 days total
            start_date = start_date_obj.strftime('%Y-%m-%d')
            end_date = end_date_obj.strftime('%Y-%m-%d')
        
        logger.info(f"Fetching aggregated forecast accuracy from {start_date} to {end_date}")
        
        # Get aggregated accuracy statistics
        accuracy_stats = get_aggregated_forecast_accuracy(start_date, end_date)
        
        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'start_date': start_date,
                'end_date': end_date,
                'accuracy_statistics': accuracy_stats
            })
        }
        
    except Exception as e:
        logger.error(f"Error in forecast_accuracy handler: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({'error': str(e)})
        }

def get_aggregated_forecast_accuracy(start_date, end_date):
    """
    Aggregate forecast vs actual errors across a date range, organized by horizon day
    Returns statistics including average, median, and 10th/90th percentiles for min and max temperatures
    """
    try:
        start_date_obj = datetime.strptime(start_date, '%Y-%m-%d')
        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d')
        today = datetime.now(PORTLAND_TZ).date()
        
        # Collect errors by horizon day
        # Structure: {horizon_days: {'min_errors': [], 'max_errors': []}}
        errors_by_horizon = {}
        
        current_date = start_date_obj
        dates_processed = 0
        
        while current_date <= end_date_obj:
            date_str = current_date.strftime('%Y-%m-%d')
            
            # Only process dates that have already occurred (need actual data)
            if current_date.date() >= today:
                current_date += timedelta(days=1)
                continue
            
            # Get forecast vs actual comparison for this date
            forecast_entries = get_all_forecast_entries_for_date(date_str)
            if not forecast_entries:
                current_date += timedelta(days=1)
                continue
            
            # Get actual temperatures
            actual_min = get_actual_temperature_for_date(date_str, 'min')
            actual_max = get_actual_temperature_for_date(date_str, 'max')
            
            if actual_min is None or actual_max is None:
                current_date += timedelta(days=1)
                continue
            
            # Process each horizon day
            for horizon_days in forecast_entries.keys():
                if horizon_days not in errors_by_horizon:
                    errors_by_horizon[horizon_days] = {
                        'min_errors': [],
                        'max_errors': []
                    }
                
                # Skip if incomplete data
                if ('min' not in forecast_entries[horizon_days] or 
                    'max' not in forecast_entries[horizon_days]):
                    continue
                
                horizon_min_stats = forecast_entries[horizon_days]['min']
                horizon_max_stats = forecast_entries[horizon_days]['max']
                
                if (horizon_min_stats.get('average') is None or 
                    horizon_max_stats.get('average') is None):
                    continue
                
                # Calculate signed errors (forecast - actual)
                min_error = horizon_min_stats['average'] - actual_min
                max_error = horizon_max_stats['average'] - actual_max
                
                errors_by_horizon[horizon_days]['min_errors'].append(min_error)
                errors_by_horizon[horizon_days]['max_errors'].append(max_error)
            
            dates_processed += 1
            current_date += timedelta(days=1)
        
        logger.info(f"Processed {dates_processed} dates with forecast data")
        
        # Calculate statistics for each horizon
        result = {}
        for horizon_days in sorted(errors_by_horizon.keys()):
            min_errors = errors_by_horizon[horizon_days]['min_errors']
            max_errors = errors_by_horizon[horizon_days]['max_errors']
            
            if not min_errors or not max_errors:
                continue
            
            # Calculate statistics for min temperature errors
            min_stats = calculate_error_statistics(min_errors)
            
            # Calculate statistics for max temperature errors
            max_stats = calculate_error_statistics(max_errors)
            
            result[f"horizon_{horizon_days}"] = {
                'horizon_days': horizon_days,
                'min_temperature': min_stats,
                'max_temperature': max_stats,
                'sample_count': len(min_errors)  # Same count for min and max
            }
        
        return result
        
    except Exception as e:
        logger.error(f"Error getting aggregated forecast accuracy: {str(e)}")
        return {}

def calculate_error_statistics(errors):
    """
    Calculate statistics for a list of errors including:
    - average (mean)
    - median (50th percentile)
    - 10th percentile
    - 90th percentile
    """
    if not errors:
        return None
    
    sorted_errors = sorted(errors)
    n = len(sorted_errors)
    
    # Calculate percentiles
    def percentile(data, p):
        """Calculate p-th percentile (0-100)"""
        if not data:
            return None
        k = (len(data) - 1) * (p / 100.0)
        f = int(k)
        c = k - f
        if f + 1 < len(data):
            return data[f] * (1 - c) + data[f + 1] * c
        return data[f]
    
    return {
        'average': round(statistics.mean(errors), 2),
        'median': round(percentile(sorted_errors, 50), 2),
        'percentile_10': round(percentile(sorted_errors, 10), 2),
        'percentile_90': round(percentile(sorted_errors, 90), 2),
        'minimum': round(min(errors), 2),
        'maximum': round(max(errors), 2)
    }

def get_all_forecast_entries_for_date(date_str):
    """
    Get all forecast entries for a specific date, organized by horizon days
    Reuses logic from forecast_temps.py
    """
    try:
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
        
        if not max_response.get('Items'):
            max_response = table.query(
                KeyConditionExpression='PK = :pk',
                ExpressionAttributeValues={
                    ':pk': max_pk_old
                }
            )
        
        result = {}
        
        # Process min temperature entries
        for item in min_response.get('Items', []):
            sk = item.get('SK', '')
            if sk.startswith('hour:'):
                continue
            
            horizon_days_str = sk
            if ':' in horizon_days_str:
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
                    'maximum': float(item['maximum_temperature'])
                }
        
        # Process max temperature entries
        for item in max_response.get('Items', []):
            sk = item.get('SK', '')
            if sk.startswith('hour:'):
                continue
            
            horizon_days_str = sk
            if ':' in horizon_days_str:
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
                    'maximum': float(item['maximum_temperature'])
                }
        
        # Only return horizons that have both min and max data
        return {k: v for k, v in result.items() if 'min' in v and 'max' in v}
        
    except Exception as e:
        logger.error(f"Error getting all forecast entries for {date_str}: {str(e)}")
        return {}

def get_actual_temperature_for_date(date_str, temp_type):
    """
    Get the actual min or max temperature for a specific date from aggregated data
    """
    try:
        response = table.query(
            KeyConditionExpression='PK = :pk',
            ExpressionAttributeValues={
                ':pk': f'actual:{date_str}'
            }
        )
        
        if response['Items']:
            aggregation_item = None
            for item in response['Items']:
                if item.get('SK') == 'aggregation':
                    aggregation_item = item
                    break
            
            if aggregation_item:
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

