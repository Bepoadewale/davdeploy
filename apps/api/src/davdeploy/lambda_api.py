"""AWS Lambda entry point for the FastAPI control plane."""

from davdeploy.runtime_config import load_runtime_config

load_runtime_config()  # before the application reads its settings

from mangum import Mangum

from davdeploy.main import app

handler = Mangum(app, lifespan="auto", api_gateway_base_path=None)
