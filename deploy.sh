#!/bin/bash

# Portland Weather Service Deployment Script

echo "🌤️  Portland Weather Service Deployment"
echo "========================================"

# Check if AWS CLI is configured
if ! aws sts get-caller-identity > /dev/null 2>&1; then
    echo "❌ AWS CLI not configured. Please run 'aws configure' first."
    exit 1
fi

# Check if CDK is installed
if ! command -v cdk &> /dev/null; then
    echo "❌ AWS CDK not installed. Installing..."
    npm install -g aws-cdk
fi

# Install Python dependencies
echo "📦 Installing Python dependencies..."
pip install -r requirements.txt

# Bootstrap CDK if needed
echo "🚀 Bootstrapping CDK..."
cdk bootstrap

# Deploy the stack
echo "🏗️  Deploying Portland Weather Service..."
cdk deploy --require-approval never

echo "✅ Deployment complete!"
echo ""
echo "📋 Next steps:"
echo "1. The API Gateway URL will be displayed above"
echo "2. Test the endpoints:"
echo "   - GET /actual (actual temperatures)"
echo "   - GET /forecast (forecast temperatures)"
echo "3. Check CloudWatch Logs for data collection activity"
echo ""
echo "🔍 Monitor your service:"
echo "- CloudWatch Logs: /aws/lambda/PortlandWeatherServiceStack-*"
echo "- DynamoDB Table: portland-weather-data"
echo "- EventBridge Rule: HourlyWeatherCollection"
