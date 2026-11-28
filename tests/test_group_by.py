"""group_by: the records of a query grouped by keys, as a query of rows with the keys and aggregates of each group."""

from datetime import UTC, date, datetime

import pytest

import inlay
from inlay import Field, Ref, entity, key, query, to_month


@entity
class Customer:
    id: Field[str] = key()
    city: Field[str]


@entity(indexes=[("customer",)])
class Order:
    id: Field[str] = key()
    customer: Ref[Customer]
    total: Field[int]
    placed: Field[datetime]


RECORDS = [
    Customer(id="ana", city="Lisbon"),
    Customer(id="bob", city="Porto"),
    Order(id="o1", customer="ana", total=100, placed=datetime(2026, 1, 5, tzinfo=UTC)),
    Order(id="o2", customer="ana", total=50, placed=datetime(2026, 2, 5, tzinfo=UTC)),
    Order(id="o3", customer="bob", total=30, placed=datetime(2026, 2, 9, tzinfo=UTC)),
]


@pytest.fixture
def db(tmp_path):
    with inlay.open(tmp_path / "shop.db") as db:
        db.register(Customer, Order)
        db.add(*RECORDS)
        yield db


stats = query(Order).group_by(key=Order.customer, total=Order.total.sum(), orders=Order.id.count())


def _rows(groups):
    return [vars(row) for row in groups]


def test_a_row_for_each_group_with_its_keys_and_values_in_key_order(db):
    assert _rows(db[stats]) == [{"customer": "ana", "total": 150, "orders": 2}, {"customer": "bob", "total": 30, "orders": 1}]


def test_groups_are_filtered_sorted_and_sliced_by_their_columns(db):
    assert [r.customer for r in db[stats].filter(stats.total > 40)] == ["ana"]
    assert [r.customer for r in db[stats].sorted(key=stats.total)] == ["bob", "ana"]
    assert [r.customer for r in db[stats].sorted(key=stats.total, reverse=True)[:1]] == ["ana"]


def test_get_and_items_go_by_the_keys(db):
    assert vars(db[stats].get("bob")) == {"customer": "bob", "total": 30, "orders": 1}
    assert db[stats].get("nobody") is None
    assert list(dict(db[stats].items())) == ["ana", "bob"]
    by_place = query(Order).group_by(key=(Order.customer.city, to_month(Order.placed)), total=Order.total.sum())
    assert db[by_place].get(("Lisbon", date(2026, 2, 1))).total == 50


def test_keys_only_give_the_distinct_keys(db):
    assert [r.placed for r in db[query(Order).group_by(key=to_month(Order.placed))]] == [date(2026, 1, 1), date(2026, 2, 1)]


def test_no_key_gives_one_row_for_all_the_records_also_for_none(db):
    whole = query(Order).group_by(total=Order.total.sum(), per_order=Order.total.sum() / Order.id.count())
    assert _rows(db[whole]) == [{"total": 180, "per_order": 60.0}]
    none = query(Order).filter(Order.total > 1000).group_by(total=Order.total.sum(), biggest=Order.total.max())
    assert _rows(db[none]) == [{"total": 0, "biggest": None}]


def test_filter_keeps_only_the_records_it_matches_in_each_group(db):
    big = query(Order).group_by(key=Order.customer, big=Order.total.sum(filter=Order.total > 40))
    assert dict((r.customer, r.big) for r in db[big]) == {"ana": 150, "bob": 0}


def test_items_of_records_go_by_their_key(db):
    assert list(dict(db[Order].items())) == ["o1", "o2", "o3"]


@pytest.mark.parametrize(
    "build, error, message",
    [
        (lambda: query(Order).group_by(key=Order.customer, total=Order.total), TypeError, "Order.total is outside an aggregate"),
        (lambda: query(Order).group_by(n=Order.id.count(Order.customer)), TypeError, "names no Ref"),
        (lambda: query(Order).group_by(key=Order.total.sum()), TypeError, "can only be the value of a projection field"),
        (lambda: query(Order).group_by(key=Order.customer, customer=Order.id.count()), TypeError, "two columns named customer"),
        (lambda: query(Customer).group_by(total=Order.total.sum()), ValueError, "group_by of Customer cannot aggregate Order"),
    ],
)
def test_a_group_that_makes_no_sense_is_refused_when_built(build, error, message):
    with pytest.raises(error, match=message):
        build()


def test_a_group_covers_the_records_the_query_kept(db):
    smallest_two = db[Order].sorted(key=Order.total)[:2].group_by(key=Order.customer, total=Order.total.sum())
    assert {r.customer: r.total for r in smallest_two} == {"ana": 50, "bob": 30}
    assert list(db[Order].filter(Order.total > 999).group_by(key=Order.customer)) == []


def test_a_computed_key_orders_the_groups(db):
    by_rest = db[Order].group_by(key=200 - Order.total, doubled=(Order.total * 2).sum())
    assert [(r.total, r.doubled) for r in by_rest] == [(100, 200), (150, 100), (170, 60)]
