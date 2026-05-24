#!/usr/bin/env python3
"""
Script to retrieve the API key for the Portland Weather Service
"""
import boto3
import sys
from botocore.exceptions import ClientError

def get_api_key():
    """Retrieve the API key from AWS API Gateway"""
    try:
        # Initialize API Gateway client
        apigateway = boto3.client('apigateway')
        
        # Get all API keys
        response = apigateway.get_api_keys()
        
        # Find our API key by name
        api_key_id = None
        for key in response['items']:
            if key.get('name') == 'portland-weather-api-key':
                api_key_id = key['id']
                break
        
        if not api_key_id:
            print("API key not found. Make sure the stack has been deployed.")
            return None
        
        # Get the API key value
        key_response = apigateway.get_api_key(apiKey=api_key_id, includeValue=True)
        api_key_value = key_response['value']
        
        print(f"API Key ID: {api_key_id}")
        print(f"API Key Value: {api_key_value}")
        print("\nUsage:")
        print("Include the API key in your requests using the 'x-api-key' header:")
        print("curl -H 'x-api-key: YOUR_API_KEY' https://your-api-gateway-url/actual")
        print("curl -H 'x-api-key: YOUR_API_KEY' https://your-api-gateway-url/forecast")
        
        return api_key_value
        
    except ClientError as e:
        print(f"Error retrieving API key: {e}")
        return None
    except Exception as e:
        print(f"Unexpected error: {e}")
        return None

if __name__ == "__main__":
    get_api_key()
