import io
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

import database

from PIL import Image

from miniapp import _sanitize_avatar


class AvatarSanitizationTests(unittest.TestCase):
    def _image_bytes(self, image_format="JPEG", size=(900, 700)):
        output = io.BytesIO()
        Image.new("RGB", size, (120, 80, 40)).save(output, format=image_format)
        return output.getvalue()

    def test_jpeg_is_reencoded_and_resized(self):
        data, mime_type, error = _sanitize_avatar(self._image_bytes())
        self.assertIsNone(error)
        self.assertEqual(mime_type, "image/jpeg")
        with Image.open(io.BytesIO(data)) as image:
            self.assertLessEqual(max(image.size), 512)
            self.assertEqual(image.format, "JPEG")

    def test_png_is_preserved_as_png(self):
        data, mime_type, error = _sanitize_avatar(self._image_bytes("PNG"))
        self.assertIsNone(error)
        self.assertEqual(mime_type, "image/png")
        with Image.open(io.BytesIO(data)) as image:
            self.assertEqual(image.format, "PNG")

    def test_unsupported_format_is_rejected(self):
        output = io.BytesIO()
        Image.new("RGB", (20, 20)).save(output, format="GIF")
        data, mime_type, error = _sanitize_avatar(output.getvalue())
        self.assertIsNone(data)
        self.assertIsNone(mime_type)
        self.assertEqual(error, "unsupported_avatar_format")

    def test_invalid_bytes_are_rejected(self):
        data, mime_type, error = _sanitize_avatar(b"not an image")
        self.assertIsNone(data)
        self.assertIsNone(mime_type)
        self.assertEqual(error, "invalid_avatar_image")


class AvatarDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "avatars.sqlite")
        self.url_patch = patch.object(database, "DATABASE_URL", None)
        self.path_patch = patch.object(database, "DATABASE", self.db_path)
        self.url_patch.start()
        self.path_patch.start()
        database.init_db()

    def tearDown(self):
        self.path_patch.stop()
        self.url_patch.stop()
        self.temp_dir.cleanup()

    def test_pending_avatar_is_hidden_until_approved_then_selectable(self):
        raw = b"safe-image-bytes"
        created = database.add_player_avatar(1001, raw, "image/jpeg")
        avatar_id = created["avatar_id"]
        self.assertIsNone(database.get_player_avatar_image(1001, avatar_id))
        reviewed = database.review_player_avatar(avatar_id, "approved")
        self.assertTrue(reviewed["ok"])
        self.assertEqual(bytes(database.get_player_avatar_image(1001, avatar_id)["image_data"]), raw)
        self.assertTrue(database.select_player_avatar(1001, avatar_id))
        self.assertTrue(database.list_player_avatars(1001)[0]["is_active"])

    def test_rejection_reason_is_saved_for_player(self):
        avatar_id = database.add_player_avatar(1002, b"image", "image/jpeg")["avatar_id"]
        result = database.review_player_avatar(avatar_id, "rejected", "Политическая агитация")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["reason"], "Политическая агитация")
        # Rejected images are intentionally deleted rather than retained as player history.
        self.assertEqual(database.list_player_avatars(1002), [])

    def test_upload_limit_counts_pending_and_approved_only(self):
        database.add_player_avatar(1003, b"one", "image/jpeg", max_slots=1)
        result = database.add_player_avatar(1003, b"two", "image/jpeg", max_slots=1)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "avatar_limit")


if __name__ == "__main__":
    unittest.main()
