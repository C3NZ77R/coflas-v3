import json


def handler(event, context):
    return {
        "statusCode": 200,
        "body": json.dumps({"ok": True, "service": "coflas-web"}),
        "headers": {"Content-Type": "application/json"},
    }
