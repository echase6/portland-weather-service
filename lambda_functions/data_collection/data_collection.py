import json
import boto3
from datetime import datetime
import logging
import os
from weather_connectors import (
    OpenWeatherCurrentConnector,
    OpenWeatherForecastConnector,
    PORTLAND_TZ
)

# Set up logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize AWS clients
dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table(os.environ['WEATHER_TABLE_NAME'])

def handler(event, context):
    """
    Lambda function to collect weather data from multiple weather APIs and store in DynamoDB.
    Currently uses OpenWeather for both current conditions and forecasts.
    """
    try:
        # Get current time in Portland timezone
        portland_now = datetime.now(PORTLAND_TZ)
        current_date = portland_now.strftime('%Y-%m-%d')
        current_hour = portland_now.strftime('%H')
        
        logger.info(f"Collecting weather data for {current_date} at hour {current_hour}")
        
        # Get API key from Systems Manager Parameter Store
        api_key = OpenWeatherCurrentConnector.get_api_key()
        if not api_key:
            logger.error("Failed to retrieve OpenWeather API key")
            return {
                'statusCode': 500,
                'body': json.dumps({'error': 'Failed to retrieve API key'})
            }
        
        # Initialize connectors
        current_connector = OpenWeatherCurrentConnector(api_key)
        forecast_connector = OpenWeatherForecastConnector(api_key)
        
        # Fetch and store current temperature
        store_current_temperature(current_connector, current_date, current_hour)
        
        # Fetch and store forecast data
        store_forecast_data(forecast_connector, current_date, current_hour)
        
        logger.info("Successfully stored weather data")
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Weather data collected successfully',
                'timestamp': portland_now.isoformat()
            })
        }
        
    except Exception as e:
        logger.error(f"Error in data collection: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def store_current_temperature(connector, date, hour):
    """
    Store current temperature data using the provided connector.
    
    Args:
        connector: Current weather conditions connector instance
        date: Current date in 'YYYY-MM-DD' format
        hour: Current hour in 'HH' format
    """
    try:
        # Fetch current weather data
        weather_data = connector.fetch_current_data()
        if not weather_data:
            logger.error("Failed to retrieve current weather data")
            return
        
        # Extract current data
        current_data = connector.extract_current_data(weather_data)
        if not current_data:
            logger.warning("No current temperature data available")
            return
        
        # Create DynamoDB item
        item = connector.create_current_dynamodb_item(current_data, date, hour)
        
        # Store in DynamoDB
        table.put_item(Item=item)
        logger.info(f"Stored current temperature: {current_data.get('temperature')}°F")
        
    except Exception as e:
        logger.error(f"Error storing current temperature: {str(e)}")


def store_forecast_data(connector, date, hour):
    """
    Store forecast temperature data using the provided connector.
    
    Args:
        connector: Forecast weather connector instance
        date: Current date in 'YYYY-MM-DD' format
        hour: Current hour in 'HH' format
    """
    try:
        # Fetch forecast weather data
        weather_data = connector.fetch_forecast_data()
        if not weather_data:
            logger.error("Failed to retrieve forecast weather data")
            return
        
        # Extract forecast items
        forecast_items = connector.extract_forecast_items(weather_data)
        if not forecast_items:
            logger.warning("No forecast data available")
            return
        
        # Store each forecast item in DynamoDB
        for item_data in forecast_items:
            # Create DynamoDB item
            item = connector.create_forecast_dynamodb_item(item_data, date, hour)
            
            # Store in DynamoDB
            table.put_item(Item=item)
            
            temp_type = 'max' if 'max_temp' in item_data else 'min'
            temp_value = item_data.get(f'{temp_type}_temp')
            forecast_date = item_data['forecast_date']
            
            logger.info(f"Stored forecast {temp_type} temperature: {temp_value}°F for {forecast_date}")
        
    except Exception as e:
        logger.error(f"Error storing forecast data: {str(e)}")
