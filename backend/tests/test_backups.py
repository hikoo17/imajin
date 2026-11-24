from __future__ import annotations

import io
import os
import unittest
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx


os.environ["AWS_IOT_ENABLED"] = "false"
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["INITIAL_ADMIN_USERNAME"] = "admin"
os.environ["INITIAL_ADMIN_PASSWORD"] = "admin-test-password"
os.environ["INITIAL_EMPLOYEE_USERNAME"] = "pegawai"
os.environ["INITIAL_EMPLOYEE_PASSWORD"] = "employee-test-password"

from main import app
from services.backups import (
    BackupArchive,
    BackupDownload,
    BackupNotFoundError,
    BackupService,
)


class StubBackupService:
    def __init__(self) -> None:
        self.opened: tuple[str, str] | None = None

    def list_backups(self) -> list[BackupArchive]:
        return [
            BackupArchive(
                category="routine",
                filename="vps-scheduled-20261115-180004.age",
                size=30_914_640,
                last_modified=datetime(2026, 11, 15, 11, 0, 10, tzinfo=UTC),
            )
        ]

    def open_backup(self, category: str, filename: str) -> BackupDownload:
        self.opened = (category, filename)
        payload = b"age-encrypted-backup"
        return BackupDownload(filename=filename, size=len(payload), body=io.BytesIO(payload))


@asynccontextmanager
async def api_client(service: StubBackupService, *, role: str | None = "admin"):
    async with app.router.lifespan_context(app):
        original = app.state.backups
        app.state.backups = service
        transport = httpx.ASGITransport(app=app)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                if role:
                    credentials = {
                        "admin": ("admin", "admin-test-password"),
                        "pegawai": ("pegawai", "employee-test-password"),
                    }[role]
                    response = await client.post(
                        "/api/auth/login",
                        json={"username": credentials[0], "password": credentials[1]},
                    )
                    assert response.status_code == 200
                yield client
        finally:
            app.state.backups = original


class BackupApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_admin_can_list_backups_without_exposing_s3_details(self) -> None:
        async with api_client(StubBackupService()) as client:
            response = await client.get("/api/admin/backups")

        self.assertEqual(response.status_code, 200)
        archive = response.json()["backups"][0]
        self.assertEqual(
            set(archive),
            {"category", "filename", "size", "last_modified"},
        )
        self.assertEqual(archive["category"], "routine")
        self.assertNotIn("bucket", response.text.lower())

    async def test_admin_can_stream_encrypted_backup(self) -> None:
        service = StubBackupService()
        filename = "vps-scheduled-20261115-180004.age"
        async with api_client(service) as client:
            response = await client.get(f"/api/admin/backups/routine/{filename}/download")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"age-encrypted-backup")
        self.assertEqual(response.headers["content-type"], "application/vnd.age")
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertIn(filename, response.headers["content-disposition"])
        self.assertEqual(service.opened, ("routine", filename))

    async def test_backup_routes_are_admin_only(self) -> None:
        service = StubBackupService()
        async with api_client(service, role="pegawai") as client:
            employee = await client.get("/api/admin/backups")
        async with api_client(service, role=None) as client:
            anonymous = await client.get("/api/admin/backups")

        self.assertEqual(employee.status_code, 403)
        self.assertEqual(anonymous.status_code, 401)


class FakePaginator:
    def __init__(self, pages_by_prefix: dict[str, list[dict]]) -> None:
        self.pages_by_prefix = pages_by_prefix

    def paginate(self, *, Prefix: str, **_kwargs):
        yield {"Contents": self.pages_by_prefix.get(Prefix, [])}


class FakeS3Client:
    def __init__(self, pages_by_prefix: dict[str, list[dict]]) -> None:
        self.paginator = FakePaginator(pages_by_prefix)

    def get_paginator(self, operation: str) -> FakePaginator:
        if operation != "list_objects_v2":
            raise AssertionError(operation)
        return self.paginator


def backup_service() -> BackupService:
    settings = SimpleNamespace(
        backup_s3_bucket="example-backups",
        backup_s3_region="ap-southeast-1",
        backup_s3_routine_prefix="routine",
        backup_s3_emergency_prefix="emergency",
        backup_s3_list_limit=200,
    )
    return BackupService(settings)


class BackupServiceTests(unittest.TestCase):
    def test_listing_filters_unknown_keys_and_orders_newest_first(self) -> None:
        service = backup_service()
        now = datetime(2026, 11, 15, 11, tzinfo=UTC)
        service._client = FakeS3Client(  # type: ignore[attr-defined]
            {
                "routine/": [
                    {
                        "Key": "routine/vps-scheduled-20261115-120003.age",
                        "Size": 30,
                        "LastModified": now - timedelta(hours=6),
                    },
                    {
                        "Key": "routine/notes.txt",
                        "Size": 10,
                        "LastModified": now,
                    },
                    {
                        "Key": "routine/nested/vps-scheduled-20261115-180004.age",
                        "Size": 30,
                        "LastModified": now,
                    },
                ],
                "emergency/": [
                    {
                        "Key": "emergency/vps-emergency-20261115-170000.age",
                        "Size": 40,
                        "LastModified": now,
                    }
                ],
            }
        )

        archives = service.list_backups()

        self.assertEqual(len(archives), 2)
        self.assertEqual(archives[0].category, "emergency")
        self.assertEqual(archives[1].filename, "vps-scheduled-20261115-120003.age")

    def test_download_rejects_non_archive_names_before_s3(self) -> None:
        service = backup_service()

        with self.assertRaises(BackupNotFoundError):
            service.open_backup("routine", "../backend.env")
        with self.assertRaises(BackupNotFoundError):
            service.open_backup("routine", "vps-scheduled-20261399-999999.age")


if __name__ == "__main__":
    unittest.main()
