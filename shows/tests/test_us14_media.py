"""US-14: add photos and videos to a diary entry."""

import os
import shutil
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from shows import media as media_rules
from shows.models import Attendance, EntryMedia

from .clickthrough import ClickThroughMixin
from .factories import PASSWORD, log, make_user

HX = {"HTTP_HX_REQUEST": "true"}


def jpeg(name="night.jpg", size=(1200, 800), with_gps=True, orientation=None):
    img = Image.new("RGB", size, (109, 40, 217))
    exif = Image.Exif()
    exif[0x010F] = "PhoneCam"  # Make
    if orientation:
        exif[0x0112] = orientation
    if with_gps:
        gps = exif.get_ifd(0x8825)
        gps[1], gps[2], gps[3], gps[4] = "N", (41.0, 53.0, 0.0), "W", (87.0, 37.0, 0.0)
    buf = BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


def png_with_alpha(name="sticker.png"):
    buf = BytesIO()
    Image.new("RGBA", (300, 300), (216, 180, 254, 128)).save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


def mp4(name="encore.mp4", brand=b"isom", size=4096):
    head = b"\x00\x00\x00\x18ftyp" + brand + b"\x00\x00\x02\x00"
    return SimpleUploadedFile(name, head + b"\x00" * (size - len(head)), content_type="video/mp4")


class MediaTestCase(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media_root, MEDIA_UPLOADS_ENABLED=True)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        self.owner = make_user("owner")
        self.att = log(self.owner)
        self.client.login(username="owner", password=PASSWORD)

    def upload(self, *files, att=None, **extra):
        return self.client.post(reverse("shows:media_upload", args=[(att or self.att).pk]), {"files": list(files)}, **extra)

    def stored(self, name):
        return Path(self.media_root, name)


class UploadPhotoTests(MediaTestCase):
    def test_owner_uploads_a_photo_and_sees_it_in_the_gallery(self):
        resp = self.upload(jpeg(), **HX)
        self.assertEqual(resp.status_code, 200)
        item = EntryMedia.objects.get()
        self.assertEqual((item.kind, item.content_type), ("photo", "image/jpeg"))
        self.assertContains(resp, "Added 1 to your entry.")
        self.assertContains(resp, reverse("shows:media_thumb", args=[item.pk]))
        self.assertTrue(self.stored(item.file.name).exists())
        self.assertTrue(self.stored(item.thumbnail.name).exists())
        self.assertTrue(item.file.name.startswith(f"entries/{self.att.pk}/"))

    def test_location_and_camera_metadata_are_removed_from_photos(self):
        original = jpeg()
        self.assertIn(0x8825, Image.open(BytesIO(original.read())).getexif())  # the test photo really has GPS
        original.seek(0)
        self.upload(original)
        item = EntryMedia.objects.get()
        with Image.open(self.stored(item.file.name)) as saved:
            self.assertEqual(len(saved.getexif()), 0)

    def test_sideways_phone_photo_is_turned_upright(self):
        self.upload(jpeg(size=(400, 300), orientation=6))  # 6 = rotate 90° to display
        item = EntryMedia.objects.get()
        self.assertEqual((item.width, item.height), (300, 400))

    def test_huge_photo_is_scaled_down_and_thumbnail_is_small(self):
        self.upload(jpeg(size=(4000, 3000), with_gps=False))
        item = EntryMedia.objects.get()
        self.assertEqual(max(item.width, item.height), media_rules.PHOTO_MAX_EDGE)
        with Image.open(self.stored(item.thumbnail.name)) as thumb:
            self.assertLessEqual(max(thumb.size), media_rules.THUMB_EDGE)

    def test_transparent_png_stays_png(self):
        self.upload(png_with_alpha())
        self.assertEqual(EntryMedia.objects.get().content_type, "image/png")

    def test_iphone_heic_photo_becomes_jpeg(self):
        import pillow_heif

        buf = BytesIO()
        try:
            pillow_heif.from_pillow(Image.new("RGB", (640, 480), (20, 20, 20))).save(buf, format="HEIF")
        except Exception as e:  # pragma: no cover - only if this build of libheif can't encode
            self.skipTest(f"HEIC encoder unavailable: {e}")
        self.upload(SimpleUploadedFile("IMG_0001.HEIC", buf.getvalue(), content_type="image/heic"))
        item = EntryMedia.objects.get()
        self.assertEqual((item.kind, item.content_type), ("photo", "image/jpeg"))
        self.assertTrue(item.file.name.endswith(".jpg"))

    def test_several_files_at_once(self):
        resp = self.upload(jpeg("a.jpg"), jpeg("b.jpg"), mp4(), **HX)
        self.assertContains(resp, "Added 3 to your entry.")
        self.assertEqual(self.att.media.count(), 3)

    def test_without_htmx_it_redirects_back_to_the_show(self):
        resp = self.upload(jpeg())
        self.assertRedirects(resp, reverse("shows:detail", args=[self.att.event_id]))
        self.assertEqual(self.att.media.count(), 1)


class UploadVideoTests(MediaTestCase):
    def test_mp4_video_is_stored_as_is(self):
        self.upload(mp4())
        item = EntryMedia.objects.get()
        self.assertEqual((item.kind, item.content_type), ("video", "video/mp4"))
        self.assertEqual(item.thumbnail.name, "")
        self.assertEqual(self.stored(item.file.name).stat().st_size, 4096)

    def test_iphone_mov_is_quicktime(self):
        self.upload(mp4("IMG_0002.MOV", brand=b"qt  "))
        self.assertEqual(EntryMedia.objects.get().content_type, "video/quicktime")

    def test_webm(self):
        data = b"\x1a\x45\xdf\xa3" + b"\x00" * 100
        self.upload(SimpleUploadedFile("clip.webm", data, content_type="video/webm"))
        self.assertEqual(EntryMedia.objects.get().content_type, "video/webm")

    def test_gallery_shows_a_video_player(self):
        self.upload(mp4())
        resp = self.client.get(reverse("shows:detail", args=[self.att.event_id]))
        self.assertContains(resp, "<video controls playsinline")


class RejectedUploadTests(MediaTestCase):
    def test_type_comes_from_the_file_not_its_name(self):
        fake = SimpleUploadedFile("totally-a-photo.jpg", b"<script>alert(1)</script>", content_type="image/jpeg")
        resp = self.upload(fake, **HX)
        self.assertEqual(resp.status_code, 422)
        self.assertContains(resp, "a photo or video we can use", status_code=422)
        self.assertFalse(EntryMedia.objects.exists())

    def test_heic_brand_is_not_mistaken_for_a_video(self):
        fake_heic = mp4("x.mp4", brand=b"heic")
        resp = self.upload(fake_heic, **HX)
        self.assertEqual(resp.status_code, 422)
        self.assertFalse(EntryMedia.objects.exists())

    def test_photo_over_the_limit(self):
        original = media_rules.MAX_PHOTO_BYTES
        media_rules.MAX_PHOTO_BYTES = 1000
        self.addCleanup(setattr, media_rules, "MAX_PHOTO_BYTES", original)
        resp = self.upload(jpeg(), **HX)
        self.assertContains(resp, "Photos can be up to", status_code=422)
        self.assertFalse(EntryMedia.objects.exists())

    def test_video_over_the_limit(self):
        original = media_rules.MAX_VIDEO_BYTES
        media_rules.MAX_VIDEO_BYTES = 1000
        self.addCleanup(setattr, media_rules, "MAX_VIDEO_BYTES", original)
        resp = self.upload(mp4(), **HX)
        self.assertContains(resp, "Videos can be up to", status_code=422)

    def test_request_too_large_is_refused_before_reading_files(self):
        from shows import views

        original = views.MAX_UPLOAD_REQUEST_BYTES
        views.MAX_UPLOAD_REQUEST_BYTES = 1000
        self.addCleanup(setattr, views, "MAX_UPLOAD_REQUEST_BYTES", original)
        resp = self.upload(mp4(), **HX)
        self.assertContains(resp, "too much for one upload", status_code=422)
        self.assertFalse(EntryMedia.objects.exists())

    def test_one_bad_file_does_not_stop_the_good_ones(self):
        bad = SimpleUploadedFile("notes.txt", b"hello", content_type="text/plain")
        resp = self.upload(jpeg(), bad, **HX)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Added 1 to your entry.")
        self.assertContains(resp, "notes.txt isn")

    def test_no_files_chosen(self):
        resp = self.client.post(reverse("shows:media_upload", args=[self.att.pk]), {}, **HX)
        self.assertContains(resp, "Choose a photo or video", status_code=422)

    def test_an_entry_holds_at_most_ten(self):
        for i in range(9):
            self.upload(mp4(f"{i}.mp4"))
        resp = self.upload(mp4("ten.mp4"), mp4("eleven.mp4"), **HX)
        self.assertEqual(self.att.media.count(), media_rules.MAX_ITEMS_PER_ENTRY)
        self.assertContains(resp, "only the first 1 was added")
        self.assertContains(resp, "maximum of 10")
        self.assertNotContains(resp, 'name="files"')

    def test_uploads_switched_off_without_storage(self):
        with self.settings(MEDIA_UPLOADS_ENABLED=False):
            resp = self.upload(jpeg(), **HX)
            self.assertContains(resp, "aren't set up", status_code=422)
            page = self.client.get(reverse("shows:detail", args=[self.att.event_id]))
        self.assertNotContains(page, 'name="files"')
        self.assertFalse(EntryMedia.objects.exists())


class OwnershipAndPrivacyTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.upload(jpeg())
        self.item = EntryMedia.objects.get()
        self.other = make_user("other")

    def as_other(self):
        self.client.logout()
        self.client.login(username="other", password=PASSWORD)

    def test_only_the_owner_can_upload(self):
        self.as_other()
        resp = self.upload(jpeg())
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(EntryMedia.objects.count(), 1)

    def test_logged_out_upload_goes_to_login(self):
        self.client.logout()
        resp = self.upload(jpeg())
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("account_login"), resp["Location"])

    def test_only_the_owner_can_delete(self):
        self.as_other()
        resp = self.client.post(reverse("shows:media_delete", args=[self.item.pk]))
        self.assertEqual(resp.status_code, 404)
        self.assertTrue(EntryMedia.objects.filter(pk=self.item.pk).exists())

    def test_public_profile_media_is_visible_to_others_but_not_editable(self):
        self.as_other()
        self.assertEqual(self.client.get(reverse("shows:media", args=[self.item.pk])).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("shows:media_thumb", args=[self.item.pk])).status_code, 200)

    def test_private_profile_media_is_hidden_from_everyone_else(self):
        self.owner.profile.is_private = True
        self.owner.profile.save()
        self.as_other()
        self.assertEqual(self.client.get(reverse("shows:media", args=[self.item.pk])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("shows:media_thumb", args=[self.item.pk])).status_code, 404)
        self.client.login(username="owner", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("shows:media", args=[self.item.pk])).status_code, 200)

    def test_files_are_served_with_the_right_type_and_private_caching(self):
        resp = self.client.get(reverse("shows:media", args=[self.item.pk]))
        self.assertEqual(resp["Content-Type"], "image/jpeg")
        self.assertIn("private", resp["Cache-Control"])
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")

    def test_diary_shows_thumbnails(self):
        resp = self.client.get(reverse("shows:diary", args=["owner"]))
        self.assertContains(resp, reverse("shows:media_thumb", args=[self.item.pk]))


class MediaClickThroughTests(ClickThroughMixin, MediaTestCase):
    def test_detail_and_diary_with_media_are_accessible_and_links_work(self):
        self.upload(jpeg(), mp4())
        for url in (reverse("shows:detail", args=[self.att.event_id]), reverse("shows:diary", args=["owner"])):
            resp = self.client.get(url)
            self.assertAccessiblePage(resp)
            self.assertLinksResolve(resp)

    def test_gallery_partial_is_accessible(self):
        resp = self.upload(jpeg(), **HX)
        self.assertAccessiblePage(resp)


class DeleteTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.upload(jpeg())
        self.item = EntryMedia.objects.get()
        self.paths = [self.stored(self.item.file.name), self.stored(self.item.thumbnail.name)]

    def test_owner_deletes_a_photo_and_its_files(self):
        resp = self.client.post(reverse("shows:media_delete", args=[self.item.pk]), **HX)
        self.assertContains(resp, "Deleted.")
        self.assertFalse(EntryMedia.objects.exists())
        self.assertFalse(any(p.exists() for p in self.paths))

    def test_deleting_the_entry_deletes_its_media(self):
        Attendance.objects.filter(pk=self.att.pk).delete()
        self.assertFalse(EntryMedia.objects.exists())
        self.assertFalse(any(p.exists() for p in self.paths))

    def test_deleting_the_entry_from_the_app_deletes_its_media(self):
        self.client.post(reverse("shows:delete", args=[self.att.pk]))
        self.assertFalse(Attendance.objects.filter(pk=self.att.pk).exists())
        self.assertFalse(any(p.exists() for p in self.paths))


class R2SettingsTests(TestCase):
    def test_local_default_is_the_filesystem(self):
        self.assertEqual(settings.STORAGES["default"]["BACKEND"], "django.core.files.storage.FileSystemStorage")
        self.assertNotIn("amazonaws", default_storage.__class__.__module__)

    def test_r2_settings_give_private_signed_links(self):
        """With the four R2 variables set, files go to R2 and links are signed and expire (no network needed)."""
        env = {**os.environ, "R2_ACCOUNT_ID": "acct123", "R2_ACCESS_KEY_ID": "id", "R2_SECRET_ACCESS_KEY": "secret",
               "R2_BUCKET_NAME": "diary-media", "DJANGO_SETTINGS_MODULE": "config.settings"}
        code = ("import django; django.setup();"
                "from django.conf import settings; from django.core.files.storage import storages; s = storages['default'];"
                "print(type(s).__name__, settings.MEDIA_UPLOADS_ENABLED); print(s.url('entries/1/x.jpg'))")
        out = subprocess.run([sys.executable, "-c", code], env=env, cwd=settings.BASE_DIR,
                             capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual(out[0], "S3Storage True")
        self.assertTrue(out[1].startswith("https://acct123.r2.cloudflarestorage.com/diary-media/entries/1/x.jpg?"))
        self.assertIn("X-Amz-Signature=", out[1])
        self.assertIn("X-Amz-Expires=3600", out[1])
