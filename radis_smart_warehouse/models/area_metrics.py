"""Read-only physical-area analytics. No stock or control-alias duplication."""


def summarize_areas(nodes, grouped, root_id=None):
    """Return per-node and global counts from (location_id, count, product_ids).

    A SKU is one product.product identity, not a string code. Sets are merged
    at every ancestor, so shared product references are counted exactly once.
    Only the numeric summaries are returned to the browser.
    """
    def empty():
        return {'distinct': 0, 'assignments': 0, 'registered': 0, 'locations': 0}

    included = {n['id']: n for n in nodes
                if not root_id or (n.get('physical_root_id') or [None])[0] == root_id}
    metrics = {i: empty() for i in included}
    products = {i: set() for i in included}
    total = empty()
    all_products = set()

    def lineage(location_id):
        current = included.get(location_id)
        while current:
            yield current['id']
            current = included.get((current.get('parent_id') or [None])[0])

    for n in included.values():
        if n['level'] == 'location':
            total['locations'] += 1
            for i in lineage(n['id']):
                metrics[i]['locations'] += 1
    for location_id, count, product_ids in grouped:
        if not count or location_id not in included or included[location_id]['level'] != 'location':
            continue
        refs = set(product_ids)
        total['assignments'] += count
        total['registered'] += 1
        all_products.update(refs)
        for i in lineage(location_id):
            metrics[i]['assignments'] += count
            metrics[i]['registered'] += 1
            products[i].update(refs)
    for i, refs in products.items():
        metrics[i]['distinct'] = len(refs)
    total['distinct'] = len(all_products)
    return metrics, total
