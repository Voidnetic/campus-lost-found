Photos for the demo items.

Name each photo after the item title (lowercase, spaces become dashes), e.g.
  casio-fx-991es-calculator.jpg   for "Casio fx-991ES calculator"
  black-backpack.jpg              for "Black backpack"

See every expected name with:
  python manage.py add_item_photos --list

Then attach them (only to items that have no photo yet, nothing is deleted):
  python manage.py add_item_photos

Big photos are fine: they are shrunk to 1200 px when attached.
Use your own photos or ones with a free licence (e.g. Unsplash, Pexels).
Never use a photo of a real ID card, CNIC or bank card.
