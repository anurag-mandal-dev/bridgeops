import json

from lambda_function import lambda_handler


def test_lambda_handler_returns_json_success_response():
    response = lambda_handler({}, None)

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {
        "status": "ok",
        "message": "BridgeOps Lambda is running",
    }
