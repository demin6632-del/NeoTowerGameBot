import io
import unittest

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


if __name__ == "__main__":
    unittest.main()
