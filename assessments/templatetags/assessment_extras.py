from django import template

register = template.Library()


@register.filter
def bar_width(value):
    """Return safe CSS width percentage with dot separator."""
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        numeric = 0.0
    numeric = max(0.0, min(100.0, numeric))
    return f"{numeric:.1f}"


@register.filter
def score_zone(value):
    """CSS zone for educational score indication."""
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        numeric = 0.0

    if numeric < 45:
        return "zone-weak"
    if numeric < 70:
        return "zone-medium"
    return "zone-strong"


@register.filter
def score_zone_label(value):
    """Human-readable score zone."""
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        numeric = 0.0

    if numeric < 45:
        return "зона поддержки"
    if numeric < 70:
        return "зона развития"
    return "сильная зона"
