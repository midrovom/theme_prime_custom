"""Pure SKU planning: never change a different policy's products."""


def plan_products(previous, incoming, operation):
    if operation == 'replace':
        return dict(incoming)
    result = dict(previous)
    if operation == 'update':
        result.update(incoming)
    elif operation == 'add':
        for product, rate in incoming.items():
            result.setdefault(product, rate)
    else:
        raise ValueError('Operación desconocida')
    return result


def counts(previous, final):
    return (len(final.keys() - previous.keys()),
            sum(previous[p] != final[p] for p in previous.keys() & final.keys()),
            len(previous.keys() - final.keys()),
            sum(previous[p] == final[p] for p in previous.keys() & final.keys()))
