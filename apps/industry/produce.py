"""Current dated produce prices. No historical invoice price overrides today's market rate."""
from decimal import Decimal

from django.db.models import Q

from apps.sales.models import PriceListItem

TYPE = "vegetable_wholesale_distribution"


def enabled(company):
    return company.business_type.code == TYPE


def price_maps(company, products, day, customer_ids):
    """General and customer-specific price per base unit, scoped to this company."""
    rows = PriceListItem.objects.filter(
        price_list__company=company, price_list__is_active=True, product__in=products,
    ).filter(
        Q(price_list__start_date__isnull=True) | Q(price_list__start_date__lte=day),
        Q(price_list__end_date__isnull=True) | Q(price_list__end_date__gte=day),
    ).filter(
        Q(price_list__customer__isnull=True) | Q(price_list__customer_id__in=customer_ids),
    ).order_by("-price_list__priority", "price_list_id", "id").values_list(
        "price_list__customer_id", "product_id", "unit_price")
    general, specific = {}, {}
    for cid, pid, price in rows:
        if cid is None:
            general.setdefault(pid, price)
        else:
            specific.setdefault(cid, {}).setdefault(pid, price)
    return general, specific


def unit_prices(product, packs, rates):
    """A dated list price is per base unit; convert it to the box/crate size.
    Without a list, preserve a product's explicitly configured pack pricing."""
    base = rates.get(product.id, product.selling_price)
    units = {"": base}
    for pack in packs:
        value = base * pack.factor if product.id in rates else pack.price
        units[str(pack.id)] = value.quantize(Decimal("0.01"))
    return units


def signature_png(value):
    """Accept a small drawn PNG only; decode and re-encode before storing private proof."""
    import base64
    import binascii
    from io import BytesIO
    from PIL import Image
    from django.core.exceptions import ValidationError

    prefix = "data:image/png;base64,"
    if not isinstance(value, str) or not value.startswith(prefix) or len(value) > 280000:
        raise ValidationError("Draw a signature before confirming delivery.")
    try:
        data = base64.b64decode(value[len(prefix):], validate=True)
        with Image.open(BytesIO(data)) as image:
            if image.format != "PNG" or not (1 <= image.width <= 1000 and 1 <= image.height <= 500):
                raise ValueError("Invalid signature dimensions")
            rgba = image.convert("RGBA")
            if not rgba.getchannel("A").getbbox():
                raise ValueError("Empty signature")
            clean = BytesIO()
            rgba.save(clean, format="PNG")
        result = prefix + base64.b64encode(clean.getvalue()).decode("ascii")
        if len(result) > 280000:
            raise ValueError("Signature too large")
        return result
    except (ValueError, OSError, binascii.Error, Image.DecompressionBombError) as exc:
        raise ValidationError("Invalid signature. Please draw it again.") from exc
