from aws_cdk import (
    Stack,
    aws_dynamodb as dynamodb,
    aws_lambda as _lambda,
    aws_events as events,
    aws_events_targets as targets,
    aws_apigateway as apigateway,
    aws_logs as logs,
    aws_iam as iam,
    Duration,
    RemovalPolicy,
)
from constructs import Construct

class PortlandWeatherServiceStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # DynamoDB table for weather data
        self.weather_table = dynamodb.Table(
            self, "WeatherDataTable",
            table_name="portland-weather-data",
            partition_key=dynamodb.Attribute(
                name="PK",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="SK",
                type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
            time_to_live_attribute="ttl"
        )

        # Create Lambda layer for requests library
        requests_layer = _lambda.LayerVersion(
            self, "RequestsLayer",
            code=_lambda.Code.from_asset("lambda_layers/requests"),
            compatible_runtimes=[_lambda.Runtime.PYTHON_3_11]
        )

        # Data collection Lambda function
        self.data_collection_lambda = _lambda.Function(
            self, "DataCollectionFunction",
            runtime=_lambda.Runtime.PYTHON_3_11,
            handler="data_collection.handler",
            code=_lambda.Code.from_asset("lambda_functions/data_collection"),
            layers=[requests_layer],
            timeout=Duration.minutes(5),
            environment={
                "WEATHER_TABLE_NAME": self.weather_table.table_name,
                "OPENWEATHER_API_KEY_PARAMETER": "/portland-weather/openweather-api-key"
            },
            log_retention=logs.RetentionDays.ONE_MONTH
        )

        # Grant DynamoDB write permissions to data collection function
        self.weather_table.grant_write_data(self.data_collection_lambda)
        
        # Grant Systems Manager Parameter Store read permissions
        self.data_collection_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "ssm:GetParameter",
                    "ssm:GetParameters"
                ],
                resources=[
                    f"arn:aws:ssm:{Stack.of(self).region}:{Stack.of(self).account}:parameter/portland-weather/openweather-api-key"
                ]
            )
        )

        # EventBridge rule for hourly execution
        hourly_rule = events.Rule(
            self, "HourlyWeatherCollection",
            schedule=events.Schedule.rate(Duration.hours(1))
        )
        hourly_rule.add_target(targets.LambdaFunction(self.data_collection_lambda))

        # Daily aggregation Lambda function
        self.daily_aggregation_lambda = _lambda.Function(
            self, "DailyAggregationFunction",
            runtime=_lambda.Runtime.PYTHON_3_11,
            handler="daily_aggregation.handler",
            code=_lambda.Code.from_asset("lambda_functions/data_collection"),
            timeout=Duration.minutes(5),
            environment={
                "WEATHER_TABLE_NAME": self.weather_table.table_name
            },
            log_retention=logs.RetentionDays.ONE_MONTH
        )

        # Grant DynamoDB read and write permissions to daily aggregation function
        self.weather_table.grant_read_data(self.daily_aggregation_lambda)
        self.weather_table.grant_write_data(self.daily_aggregation_lambda)

        # EventBridge rule for daily aggregation at 12:30 AM Pacific time
        daily_aggregation_rule = events.Rule(
            self, "DailyAggregation",
            schedule=events.Schedule.cron(
                minute="30",
                hour="8",  # 12:30 AM PST = 8:30 AM UTC (8:30 AM UTC during PST, 7:30 AM UTC during PDT)
                day="*",
                month="*",
                year="*"
            )
        )
        daily_aggregation_rule.add_target(targets.LambdaFunction(self.daily_aggregation_lambda))

        # API Lambda functions
        self.actual_temps_lambda = _lambda.Function(
            self, "ActualTempsFunction",
            runtime=_lambda.Runtime.PYTHON_3_11,
            handler="actual_temps.handler",
            code=_lambda.Code.from_asset("lambda_functions/api"),
            timeout=Duration.seconds(30),
            environment={
                "WEATHER_TABLE_NAME": self.weather_table.table_name
            },
            log_retention=logs.RetentionDays.ONE_MONTH
        )

        self.forecast_temps_lambda = _lambda.Function(
            self, "ForecastTempsFunction",
            runtime=_lambda.Runtime.PYTHON_3_11,
            handler="forecast_temps.handler",
            code=_lambda.Code.from_asset("lambda_functions/api"),
            timeout=Duration.seconds(30),
            environment={
                "WEATHER_TABLE_NAME": self.weather_table.table_name
            },
            log_retention=logs.RetentionDays.ONE_MONTH
        )

        self.forecast_accuracy_lambda = _lambda.Function(
            self, "ForecastAccuracyFunction",
            runtime=_lambda.Runtime.PYTHON_3_11,
            handler="forecast_accuracy.handler",
            code=_lambda.Code.from_asset("lambda_functions/api"),
            timeout=Duration.seconds(60),  # May need more time for aggregating multiple dates
            environment={
                "WEATHER_TABLE_NAME": self.weather_table.table_name
            },
            log_retention=logs.RetentionDays.ONE_MONTH
        )

        # Grant DynamoDB read permissions to API functions
        self.weather_table.grant_read_data(self.actual_temps_lambda)
        self.weather_table.grant_read_data(self.forecast_temps_lambda)
        self.weather_table.grant_read_data(self.forecast_accuracy_lambda)

        # API Gateway
        api = apigateway.RestApi(
            self, "WeatherApi",
            rest_api_name="Portland Weather Service",
            description="API for Portland weather data",
            default_cors_preflight_options=apigateway.CorsOptions(
                allow_origins=apigateway.Cors.ALL_ORIGINS,
                allow_methods=apigateway.Cors.ALL_METHODS
            )
        )

        # Create API Key and Usage Plan for authentication
        api_key = apigateway.ApiKey(
            self, "WeatherApiKey",
            description="API Key for Portland Weather Service",
            api_key_name="portland-weather-api-key"
        )

        # Create usage plan
        usage_plan = api.add_usage_plan(
            "WeatherUsagePlan",
            name="Portland Weather Usage Plan",
            description="Usage plan for Portland Weather API",
            api_stages=[
                apigateway.UsagePlanPerApiStage(
                    api=api,
                    stage=api.deployment_stage
                )
            ],
            throttle=apigateway.ThrottleSettings(
                rate_limit=4,  # 4 requests per minute
                burst_limit=8  # 8 burst capacity (2x rate limit)
            ),
            quota=apigateway.QuotaSettings(
                limit=100,  # 100 requests per day
                period=apigateway.Period.DAY
            )
        )

        # Associate API key with usage plan
        usage_plan.add_api_key(api_key)

        # Actual temperatures endpoint with API key requirement
        actual_temps = api.root.add_resource("actual")
        actual_temps.add_method(
            "GET",
            apigateway.LambdaIntegration(self.actual_temps_lambda),
            api_key_required=True
        )

        # Forecast temperatures endpoint with API key requirement
        forecast_temps = api.root.add_resource("forecast")
        forecast_temps.add_method(
            "GET",
            apigateway.LambdaIntegration(self.forecast_temps_lambda),
            api_key_required=True
        )

        # Forecast accuracy endpoint with API key requirement
        forecast_accuracy = api.root.add_resource("forecast-accuracy")
        forecast_accuracy.add_method(
            "GET",
            apigateway.LambdaIntegration(self.forecast_accuracy_lambda),
            api_key_required=True
        )

        # Grant API Gateway permission to invoke Lambda functions
        # Using a more permissive source ARN pattern
        self.actual_temps_lambda.add_permission(
            "AllowApiGatewayInvoke",
            principal=iam.ServicePrincipal("apigateway.amazonaws.com"),
            action="lambda:InvokeFunction",
            source_arn=f"arn:aws:execute-api:{Stack.of(self).region}:{Stack.of(self).account}:{api.rest_api_id}/*/*"
        )

        self.forecast_temps_lambda.add_permission(
            "AllowApiGatewayInvoke",
            principal=iam.ServicePrincipal("apigateway.amazonaws.com"),
            action="lambda:InvokeFunction",
            source_arn=f"arn:aws:execute-api:{Stack.of(self).region}:{Stack.of(self).account}:{api.rest_api_id}/*/*"
        )

        self.forecast_accuracy_lambda.add_permission(
            "AllowApiGatewayInvoke",
            principal=iam.ServicePrincipal("apigateway.amazonaws.com"),
            action="lambda:InvokeFunction",
            source_arn=f"arn:aws:execute-api:{Stack.of(self).region}:{Stack.of(self).account}:{api.rest_api_id}/*/*"
        )

        # Output the API key value for reference
        from aws_cdk import CfnOutput
        CfnOutput(
            self, "ApiKeyId",
            value=api_key.key_id,
            description="API Key ID for Portland Weather Service"
        )
