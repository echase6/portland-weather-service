@echo off
REM Portland Weather Service Deployment Script for Windows

echo 🌤️  Portland Weather Service Deployment
echo ========================================

REM Check if AWS CLI is configured
aws sts get-caller-identity >nul 2>&1
if errorlevel 1 (
    echo ❌ AWS CLI not configured. Please run 'aws configure' first.
    exit /b 1
)

REM Check if CDK is installed
where cdk >nul 2>&1
if errorlevel 1 (
    echo ❌ AWS CDK not installed. Installing...
    npm install -g aws-cdk
)

REM Install Python dependencies
echo 📦 Installing Python dependencies...
pip install -r requirements.txt

REM Bootstrap CDK if needed
echo 🚀 Bootstrapping CDK...
cdk bootstrap

REM Deploy the stack
echo 🏗️  Deploying Portland Weather Service...
cdk deploy --require-approval never

echo ✅ Deployment complete!
echo.
echo 📋 Next steps:
echo 1. The API Gateway URL will be displayed above
echo 2. Test the endpoints:
echo    - GET /actual (actual temperatures)
echo    - GET /forecast (forecast temperatures)
echo 3. Check CloudWatch Logs for data collection activity
echo.
echo 🔍 Monitor your service:
echo - CloudWatch Logs: /aws/lambda/PortlandWeatherServiceStack-*
echo - DynamoDB Table: portland-weather-data
echo - EventBridge Rule: HourlyWeatherCollection
