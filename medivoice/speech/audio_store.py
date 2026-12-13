"""Encrypted storage for consented audio only (PRD §7, §10, FR-09)."""
from __future__ import annotations

from pathlib import Path

from ..config import get_settings
from ..crypto import decrypt_bytes, encrypt_bytes
from ..models import new_id


def _local_dir() -> Path:
    d = get_settings().data_dir / "audio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_audio(session_id: str, data: bytes) -> str:
    s = get_settings()
    blob = encrypt_bytes(data)
    key = f"{session_id}/{new_id()}.bin"
    if s.audio_store == "s3":
        import boto3

        boto3.client("s3", endpoint_url=s.s3_endpoint_url).put_object(
            Bucket=s.s3_bucket, Key=key, Body=blob, ServerSideEncryption="AES256")
        return f"s3://{s.s3_bucket}/{key}"
    path = _local_dir() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    return f"local://{key}"


def load_audio(ref: str) -> bytes:
    if ref.startswith("local://"):
        return decrypt_bytes((_local_dir() / ref.removeprefix("local://")).read_bytes())
    raise NotImplementedError("Only local audio retrieval is implemented in the MVP")


def delete_session_audio(session_id: str) -> int:
    s = get_settings()
    if s.audio_store == "s3":
        import boto3

        client = boto3.client("s3", endpoint_url=s.s3_endpoint_url)
        objs = client.list_objects_v2(Bucket=s.s3_bucket, Prefix=f"{session_id}/").get("Contents", [])
        for obj in objs:
            client.delete_object(Bucket=s.s3_bucket, Key=obj["Key"])
        return len(objs)
    folder = _local_dir() / session_id
    if not folder.exists():
        return 0
    count = 0
    for f in folder.iterdir():
        f.unlink()
        count += 1
    folder.rmdir()
    return count
