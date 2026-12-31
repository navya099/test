from .models import compact

def select(catalog, *, component=None, railway=None, structure=None, category2=None, category3=None):
    filters = dict(component=component,railway=railway,structure=structure,category2=category2,category3=category3)
    return [r for r in catalog['objects'] if all(v is None or compact(r[k]).casefold()==compact(v).casefold() for k,v in filters.items())]
