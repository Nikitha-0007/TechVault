"""Optional versioned archive. Store only application-encrypted bytes."""

import hashlib
import os
from urllib.parse import urlparse


def client():
    import boto3
    from botocore.config import Config

    endpoint = os.getenv("TV_S3_ENDPOINT") or None
    if (
        endpoint
        and urlparse(endpoint).scheme != "https"
        and urlparse(endpoint).hostname not in ("localhost", "127.0.0.1")
    ):
        raise ValueError("TLS required for non-local S3")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        config=Config(
            signature_version="s3v4",
            connect_timeout=4,
            read_timeout=10,
            retries={"total_max_attempts": 2},
        ),
    )


def store(row):
    bucket = os.environ["TV_S3_BUCKET"]
    s3 = client()
    if s3.get_bucket_versioning(Bucket=bucket).get("Status") != "Enabled":
        raise RuntimeError("Bucket versioning required")
    key = "resumes/" + hashlib.sha256(row["org"].encode()).hexdigest() + "/" + row["id"]
    res = s3.put_object(
        Bucket=bucket, Key=key, Body=row["payload"], ServerSideEncryption="AES256"
    )
    ref = (key, res["VersionId"], hashlib.sha256(row["payload"]).hexdigest())
    fetch(*ref)
    return ref


def fetch(key, version, checksum):
    response = client().get_object(
        Bucket=os.environ["TV_S3_BUCKET"], Key=key, VersionId=version
    )
    data = response["Body"].read(30 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != checksum:
        raise RuntimeError("Archive integrity error")
    return data
