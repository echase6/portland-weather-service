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
    Lambda function to return actual min/max temperatures for each date
    """
    try:
        # Validate API key
        if not validate_api_key(event):
            return {
                'statusCode': 401,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps({'error': 'Unauthorized: Invalid or missing API key'})
            }

        # Parse query parameters
        query_params = event.get('queryStringParameters') or {}
        start_date = query_params.get('start_date')
        end_date = query_params.get('end_date')
        
        # Default to last 7 days if no dates provided
        if not start_date or not end_date:
            end_date_obj = datetime.now(PORTLAND_TZ)
            start_date_obj = end_date_obj - timedelta(days=7)
            start_date = start_date_obj.strftime('%Y-%m-%d')
            end_date = end_date_obj.strftime('%Y-%m-%d')
        
        logger.info(f"Fetching actual temperatures from {start_date} to {end_date}")
        
        # Get actual temperature data
        actual_temps = get_actual_temperatures(start_date, end_date)
        
        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'start_date': start_date,
                'end_date': end_date,
                'actual_temperatures': actual_temps
            })
        }
        
    except Exception as e:
        logger.error(f"Error in actual_temps handler: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({'error': str(e)})
        }

def validate_api_key(event):
    """
    Validate API key from the request
    """
    try:
        # Check for API key in headers (x-api-key is the standard header for API Gateway)
        api_key = event.get('headers', {}).get('x-api-key') or event.get('headers', {}).get('X-API-Key')
        
        if not api_key:
            logger.warning("No API key provided in request headers")
            return False
        
        # In a production environment, you might want to validate the API key
        # against a database or use AWS API Gateway's built-in validation
        # For now, we'll just check that a key is present
        # API Gateway will handle the actual validation since we set api_key_required=True
        
        logger.info("API key validation passed")
        return True
        
    except Exception as e:
        logger.error(f"Error validating API key: {str(e)}")
        return False

def get_actual_temperatures(start_date, end_date):
    """
    Retrieve actual min/max temperatures for the specified date range
    """
    try:
        start_date_obj = datetime.strptime(start_date, '%Y-%m-%d')
        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d')
        
        actual_temps = {}
        current_date = start_date_obj
        
        while current_date <= end_date_obj:
            date_str = current_date.strftime('%Y-%m-%d')
            
            # Query for min and max temperatures for this date
            min_temp = get_actual_temperature_for_date(date_str, 'min')
            max_temp = get_actual_temperature_for_date(date_str, 'max')
            
            actual_temps[date_str] = {
                'min_temperature': min_temp,
                'max_temperature': max_temp
            }
            
            current_date += timedelta(days=1)
        
        return actual_temps
        
    except Exception as e:
        logger.error(f"Error getting actual temperatures: {str(e)}")
        return {}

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
