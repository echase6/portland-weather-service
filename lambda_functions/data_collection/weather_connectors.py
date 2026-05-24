"""
Weather API connector classes for different weather providers.
Each connector handles the specific business logic for its API.
"""
import os
import boto3
import requests
import logging
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from abc import ABC, abstractmethod
from typing import Dict, List, Optional

# Set up logging
logger = logging.getLogger()

# Portland timezone and coordinates
PORTLAND_TZ = ZoneInfo('America/Los_Angeles')
PORTLAND_LAT = 45.5152
PORTLAND_LON = -122.6784


def _to_decimal_1dp(value):
    """
    Convert a numeric value to Decimal with 1 decimal place.
    """
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal('0.1'))


class BaseWeatherConnector(ABC):
    """
    Abstract base class for weather forecast connectors.
    Each weather API provider should implement this interface.
    """
    
    @property
    @abstractmethod
    def vendor_id(self) -> str:
        """
        Return the vendor ID used in DynamoDB PK format.
        Examples: "1" for OpenWeather, "2" for another provider
        """
        pass
    
    @abstractmethod
    def fetch_forecast_data(self) -> Optional[Dict]:
        """
        Fetch forecast data from the weather API.
        Returns the raw API response data or None if failed.
        """
        pass
    
    @abstractmethod
    def extract_forecast_items(self, weather_data: Dict) -> List[Dict]:
        """
        Extract forecast items from raw API response.
        Returns a list of forecast items, each containing:
        - forecast_date: str in 'YYYY-MM-DD' format
        - max_temp: float or None
        - min_temp: float or None
        - weather_description: str
        - humidity: int or None
        - pressure: int or None
        """
        pass
    
    def create_forecast_dynamodb_item(self, item_data: Dict, date: str, hour: str) -> Dict:
        """
        Create a DynamoDB item for forecast data.
        This is shared across all connectors since the format is standardized.
        
        Args:
            item_data: Dictionary containing the forecast item data with fields like
                      max_temp, min_temp, weather_description, humidity, pressure
            date: Current date in 'YYYY-MM-DD' format (when forecast was made)
            hour: Current hour in 'HH' format
            
        Returns:
            Dictionary ready to be written to DynamoDB
        """
        portland_now = datetime.now(PORTLAND_TZ)
        temp_value = item_data.get('max_temp') or item_data.get('min_temp')
        temp_type = 'max' if 'max_temp' in item_data else 'min'
        forecast_date = item_data['forecast_date']
        
        return {
            'PK': f'forecast:{temp_type}:{self.vendor_id}:{forecast_date}',
            'SK': f'hour:{hour}',
            'temperature': _to_decimal_1dp(temp_value),
            'weather_description': item_data.get('weather_description', ''),
            'humidity': item_data.get('humidity'),
            'pressure': item_data.get('pressure'),
            'timestamp': portland_now.isoformat(),
            'ttl': int((datetime.now() + timedelta(days=14)).timestamp())
        }


class BaseCurrentConditionsConnector(ABC):
    """
    Abstract base class for current weather conditions connectors.
    Each weather API provider should implement this interface.
    """
    
    @abstractmethod
    def fetch_current_data(self) -> Optional[Dict]:
        """
        Fetch current weather conditions from the weather API.
        Returns the raw API response data or None if failed.
        """
        pass
    
    @abstractmethod
    def extract_current_data(self, weather_data: Dict) -> Optional[Dict]:
        """
        Extract current weather data from raw API response.
        Returns a dictionary containing:
        - temperature: float or None
        - feels_like: float or None
        - humidity: int or None
        - pressure: int or None
        - weather_description: str
        """
        pass
    
    def create_current_dynamodb_item(self, current_data: Dict, date: str, hour: str) -> Dict:
        """
        Create a DynamoDB item for current weather conditions.
        This is shared across all connectors since the format is standardized.
        
        Args:
            current_data: Dictionary containing the current weather data
            date: Current date in 'YYYY-MM-DD' format
            hour: Current hour in 'HH' format
            
        Returns:
            Dictionary ready to be written to DynamoDB
        """
        portland_now = datetime.now(PORTLAND_TZ)
        
        return {
            'PK': f'current:{date}',
            'SK': f'hour:{hour}',
            'temperature': _to_decimal_1dp(current_data.get('temperature')),
            'feels_like': _to_decimal_1dp(current_data.get('feels_like', current_data.get('temperature'))),
            'humidity': current_data.get('humidity'),
            'pressure': current_data.get('pressure'),
            'weather_description': current_data.get('weather_description', ''),
            'timestamp': portland_now.isoformat(),
            'ttl': int((datetime.now() + timedelta(days=14)).timestamp())
        }


class OpenWeatherForecastConnector(BaseWeatherConnector):
    """
    Connector for OpenWeather One Call API 3.0 forecast data.
    """
    
    @staticmethod
    def get_api_key():
        """
        Retrieve OpenWeather API key from AWS Systems Manager Parameter Store.
        
        Returns:
            str: The API key, or None if retrieval fails
        """
        try:
            ssm = boto3.client('ssm')
            parameter_name = os.environ.get('OPENWEATHER_API_KEY_PARAMETER', '/portland-weather/openweather-api-key')
            response = ssm.get_parameter(
                Name=parameter_name,
                WithDecryption=True
            )
            return response['Parameter']['Value']
        except Exception as e:
            logger.error(f"Error retrieving OpenWeather API key from Parameter Store: {str(e)}")
            return None
    
    def __init__(self, api_key: str):
        """
        Initialize the OpenWeather forecast connector.
        
        Args:
            api_key: OpenWeather API key
        """
        self.api_key = api_key
        self.vendor_id_value = "1"
    
    @property
    def vendor_id(self) -> str:
        return self.vendor_id_value
    
    def fetch_forecast_data(self) -> Optional[Dict]:
        """
        Fetch forecast data from OpenWeather One Call API 3.0 for Portland, OR.
        """
        try:
            url = "https://api.openweathermap.org/data/3.0/onecall"
            
            params = {
                'lat': PORTLAND_LAT,
                'lon': PORTLAND_LON,
                'appid': self.api_key,
                'units': 'imperial',  # Use Fahrenheit
                'exclude': 'minutely,alerts'  # Exclude data we don't need
            }
            
            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()
            
            return response.json()
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching forecast data from OpenWeather API: {str(e)}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error fetching forecast data: {str(e)}")
            return None
    
    def extract_forecast_items(self, weather_data: Dict) -> List[Dict]:
        """
        Extract forecast items from OpenWeather API response.
        Returns a list of forecast dictionaries for days 1-8 (skipping today).
        """
        forecast_items = []
        
        try:
            if 'daily' not in weather_data:
                logger.warning("No 'daily' forecast data found in OpenWeather API response")
                return forecast_items
            
            daily_forecasts = weather_data['daily']
            portland_now = datetime.now(PORTLAND_TZ)
            
            # Process daily forecasts (skip today since we already have current data)
            for i, day_forecast in enumerate(daily_forecasts[1:], 1):  # Skip first day (today)
                forecast_date = (portland_now + timedelta(days=i)).strftime('%Y-%m-%d')
                
                # Extract temperature data
                temp_data = day_forecast.get('temp', {})
                max_temp = temp_data.get('max')
                min_temp = temp_data.get('min')
                
                # Extract weather description
                weather_info = day_forecast.get('weather', [{}])[0]
                weather_description = weather_info.get('description', '')
                
                # Create separate items for max and min temps
                if max_temp is not None:
                    forecast_items.append({
                        'forecast_date': forecast_date,
                        'max_temp': max_temp,
                        'weather_description': weather_description,
                        'humidity': day_forecast.get('humidity'),
                        'pressure': day_forecast.get('pressure')
                    })
                
                if min_temp is not None:
                    forecast_items.append({
                        'forecast_date': forecast_date,
                        'min_temp': min_temp,
                        'weather_description': weather_description,
                        'humidity': day_forecast.get('humidity'),
                        'pressure': day_forecast.get('pressure')
                    })
                    
        except Exception as e:
            logger.error(f"Error extracting forecast items from OpenWeather data: {str(e)}")
        
        return forecast_items


class OpenWeatherCurrentConnector(BaseCurrentConditionsConnector):
    """
    Connector for OpenWeather One Call API 3.0 current conditions data.
    """
    
    @staticmethod
    def get_api_key():
        """
        Retrieve OpenWeather API key from AWS Systems Manager Parameter Store.
        
        Returns:
            str: The API key, or None if retrieval fails
        """
        try:
            ssm = boto3.client('ssm')
            parameter_name = os.environ.get('OPENWEATHER_API_KEY_PARAMETER', '/portland-weather/openweather-api-key')
            response = ssm.get_parameter(
                Name=parameter_name,
                WithDecryption=True
            )
            return response['Parameter']['Value']
        except Exception as e:
            logger.error(f"Error retrieving OpenWeather API key from Parameter Store: {str(e)}")
            return None
    
    def __init__(self, api_key: str):
        """
        Initialize the OpenWeather current conditions connector.
        
        Args:
            api_key: OpenWeather API key
        """
        self.api_key = api_key
    
    def fetch_current_data(self) -> Optional[Dict]:
        """
        Fetch current weather conditions from OpenWeather One Call API 3.0 for Portland, OR.
        """
        try:
            url = "https://api.openweathermap.org/data/3.0/onecall"
            
            params = {
                'lat': PORTLAND_LAT,
                'lon': PORTLAND_LON,
                'appid': self.api_key,
                'units': 'imperial',  # Use Fahrenheit
                'exclude': 'minutely,alerts'  # Exclude data we don't need
            }
            
            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()
            
            return response.json()
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching current data from OpenWeather API: {str(e)}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error fetching current data: {str(e)}")
            return None
    
    def extract_current_data(self, weather_data: Dict) -> Optional[Dict]:
        """
        Extract current weather data from OpenWeather API response.
        """
        try:
            if 'current' not in weather_data:
                logger.warning("No 'current' data found in OpenWeather API response")
                return None
            
            current_data = weather_data['current']
            current_temp = current_data.get('temp')
            
            if current_temp is None:
                logger.warning("No current temperature data found in OpenWeather API response")
                return None
            
            return {
                'temperature': current_temp,
                'feels_like': current_data.get('feels_like', current_temp),
                'humidity': current_data.get('humidity'),
                'pressure': current_data.get('pressure'),
                'weather_description': current_data.get('weather', [{}])[0].get('description', '')
            }
            
        except Exception as e:
            logger.error(f"Error extracting current data from OpenWeather response: {str(e)}")
            return None

