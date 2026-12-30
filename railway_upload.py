"""Server-only Railway S3 adapter; nothing is enabled by just importing it."""
import os
from urllib.parse import urlsplit

PART_BYTES_S3=32_000_000
S3_SOURCE="source-s3-v1.mp4"


def required_settings():
    key,secret,bucket,endpoint=(os.getenv("RABBIT_S3_"+n,"") for n in ("ACCESS_KEY_ID","SECRET_ACCESS_KEY","BUCKET","ENDPOINT"))
    u=urlsplit(endpoint)
    if not (key and secret and bucket and u.scheme=="https" and u.hostname and
            u.hostname.endswith(".storageapi.dev") and not u.username and not u.password and
            not u.port and u.path in ("","/") and not u.query and not u.fragment and
            all(c.isascii() and (c.islower() or c.isdigit() or c=="-") for c in bucket)):
        raise RuntimeError("Invalid private bucket configuration")
    return key,secret,bucket,endpoint


def origin():
    _,_,bucket,endpoint=required_settings()
    return "https://"+bucket+"."+urlsplit(endpoint).hostname


def client():
    import boto3
    from botocore.config import Config
    key,secret,bucket,endpoint=required_settings()
    return boto3.client("s3",endpoint_url=endpoint,region_name=os.getenv("RABBIT_S3_REGION","auto"),
        aws_access_key_id=key,aws_secret_access_key=secret,config=Config(signature_version="s3v4",
        s3={"addressing_style":"virtual"},request_checksum_calculation="when_required",
        response_checksum_validation="when_required",connect_timeout=8,read_timeout=120,retries={"max_attempts":1})),bucket


def get_response(key):
    s3,bucket=client()
    return s3.get_object(Bucket=bucket,Key=key)["Body"]
