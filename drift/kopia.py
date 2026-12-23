"""Encrypted copies of the database in a storage with the S3 protocol.

Runs in a container of its own that never sees the database. It has the public key
only, so whoever takes over the server cannot read the copies.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta

import boto3
import pyrage
from botocore.config import Config

KEEP = timedelta(days=30)
PREFIX = "bok-"


def main(arguments: list[str]) -> int:
    bucket = boto3.resource(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        region_name=os.environ["S3_REGION"],
        # Storages other than Amazon's do not all know the newer checksums.
        config=Config(
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    ).Bucket(os.environ["S3_BUCKET"])
    match arguments:
        case ["spara"]:
            save(bucket, sys.stdin.buffer.read())
        case ["lista"]:
            for copy in bucket.objects.filter(Prefix=PREFIX):
                print(f"{copy.key}  {copy.size} byte")
        case ["hamta", name]:
            sys.stdout.buffer.write(bucket.Object(name).get()["Body"].read())
        case _:
            print("okänt kommando", file=sys.stderr)
            return 2
    return 0


def save(bucket, dump: bytes) -> None:
    """Save a copy, and only then remove the old ones."""
    if not dump:
        raise SystemExit("kopian är tom, inget är sparat")
    key = pyrage.x25519.Recipient.from_str(os.environ["KOPIA_PUBLIK_NYCKEL"])
    now = datetime.now(UTC)
    name = f"{PREFIX}{now:%Y%m%dT%H%M%SZ}.dump.age"
    body = pyrage.encrypt(dump, [key])
    bucket.put_object(Key=name, Body=body)
    if bucket.Object(name).content_length != len(body):
        raise SystemExit("kopian blev inte hel i lagringen")
    for copy in bucket.objects.filter(Prefix=PREFIX):
        if saved_at(copy.key) < now - KEEP:
            copy.delete()
    print(f"Sparad: {name}")


def saved_at(name: str) -> datetime:
    """When a copy was made. The name says it, also if the file has been moved."""
    stamp = name.removeprefix(PREFIX).removesuffix(".dump.age")
    return datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
