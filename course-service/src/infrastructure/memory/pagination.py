from collections.abc import Iterable

from src.application.queries import Page, PageQuery


def paginate[T](items: Iterable[T], query: PageQuery) -> Page[T]:
    ordered = sorted(
        items,
        key=lambda item: getattr(item, query.sort_by),
        reverse=query.descending,
    )
    return Page(
        items=ordered[query.offset : query.offset + query.limit],
        total=len(ordered),
        offset=query.offset,
        limit=query.limit,
    )
