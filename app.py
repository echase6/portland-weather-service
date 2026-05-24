#!/usr/bin/env python3
import aws_cdk as cdk
from portland_weather_service.portland_weather_service_stack import PortlandWeatherServiceStack

app = cdk.App()
PortlandWeatherServiceStack(app, "PortlandWeatherServiceStack",
    env=cdk.Environment(account="417575303782", region="us-west-2")
)

app.synth()
