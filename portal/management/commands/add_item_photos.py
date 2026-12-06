"""Attach photos to existing items, matched by file name.

Put photos in portal/demo_photos/ named after the item title, for example
"casio-fx-991es-calculator.jpg" for every item called "Casio fx-991ES
calculator". Then run:

    python manage.py add_item_photos          # adds photos to items that have none
    python manage.py add_item_photos --list   # shows which file names are expected

Nothing is deleted: items that already have a photo are left alone, so it is
safe to run on the live site.

OOP: ENCAPSULATION (PhotoLibrary hides how files are found, matched and
resized) and INHERITANCE (Command extends Django's BaseCommand).
"""
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils.text import slugify
from PIL import Image, ImageOps

from portal.models import Item, ItemImage

DEFAULT_FOLDER = Path(settings.BASE_DIR) / "portal" / "demo_photos"


class PhotoLibrary:
    """A folder of photos, looked up by the slug of an item title."""

    extensions = {".jpg", ".jpeg", ".png", ".webp"}
    max_size = 1200  # longest side in pixels; keeps uploads small

    def __init__(self, folder):
        self.folder = Path(folder)
        self._files = {
            p.stem.lower(): p for p in sorted(self.folder.glob("*")) if p.suffix.lower() in self.extensions
        } if self.folder.is_dir() else {}

    def __len__(self):
        return len(self._files)

    @staticmethod
    def key_for(title):
        return slugify(title)

    def find(self, title):
        return self._files.get(self.key_for(title))

    def as_jpeg(self, path):
        """The photo, turned the right way up, shrunk and saved as JPEG."""
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((self.max_size, self.max_size))
            out = BytesIO()
            img.save(out, "JPEG", quality=82, optimize=True)
        return ContentFile(out.getvalue(), name=f"{path.stem}.jpg")


class Command(BaseCommand):
    help = "Attach photos from portal/demo_photos/ to items with matching titles."

    def add_arguments(self, parser):
        parser.add_argument("--folder", default=str(DEFAULT_FOLDER), help="Folder with the photos.")
        parser.add_argument("--list", action="store_true", help="Only list the expected file names.")

    def handle(self, *args, **opts):
        library = PhotoLibrary(opts["folder"])
        items = Item.objects.filter(images__isnull=True).order_by("title")
        if opts["list"]:
            titles = sorted({i.title for i in items})
            self.stdout.write(f"{len(titles)} item titles without photos. Name the files like this:")
            for title in titles:
                mark = "found" if library.find(title) else "missing"
                self.stdout.write(f"  {PhotoLibrary.key_for(title)}.jpg   ({title}) [{mark}]")
            return
        added, cache = 0, {}
        for item in items:
            path = library.find(item.title)
            if not path:
                continue
            if path not in cache:
                cache[path] = library.as_jpeg(path).read()
            ItemImage.objects.create(item=item, image=ContentFile(cache[path], name=f"{path.stem}.jpg"))
            added += 1
        self.stdout.write(self.style.SUCCESS(
            f"Added {added} photos from {len(library)} files in {library.folder}."))
