import pytest
from fastapi.testclient import TestClient

from main import app, reset_storage

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean():
    reset_storage()


def setup_book_and_member():
    book = client.post("/books", json={"title": "어린 왕자", "author": "생텍쥐페리"}).json()
    member = client.post("/members", json={"name": "홍길동"}).json()
    return book, member


def test_register_book():
    r = client.post("/books", json={"title": "어린 왕자", "author": "생텍쥐페리"})
    assert r.status_code == 201
    assert r.json() == {"id": 1, "title": "어린 왕자", "author": "생텍쥐페리", "available": True}
    assert len(client.get("/books").json()) == 1


def test_borrow_and_return_flow():
    book, member = setup_book_and_member()
    r = client.post("/loans", json={"member_id": member["id"], "book_id": book["id"]})
    assert r.status_code == 201
    loan = r.json()
    assert client.get(f"/books/{book['id']}").json()["available"] is False
    assert client.get("/books", params={"available": True}).json() == []
    assert len(client.get(f"/members/{member['id']}/loans").json()) == 1

    # 중복 대출 불가
    r = client.post("/loans", json={"member_id": member["id"], "book_id": book["id"]})
    assert r.status_code == 409

    # 반납
    r = client.post(f"/loans/{loan['id']}/return")
    assert r.status_code == 200
    assert r.json()["returned_at"] is not None
    assert client.get(f"/books/{book['id']}").json()["available"] is True
    assert client.get(f"/members/{member['id']}/loans").json() == []

    # 중복 반납 불가
    assert client.post(f"/loans/{loan['id']}/return").status_code == 409

    # 재대출 가능
    r = client.post("/loans", json={"member_id": member["id"], "book_id": book["id"]})
    assert r.status_code == 201
    assert len(client.get("/loans").json()) == 2


def test_not_found_cases():
    book, member = setup_book_and_member()
    assert client.get("/books/999").status_code == 404
    assert client.post("/loans", json={"member_id": 999, "book_id": book["id"]}).status_code == 404
    assert client.post("/loans", json={"member_id": member["id"], "book_id": 999}).status_code == 404
    assert client.post("/loans/999/return").status_code == 404
    assert client.get("/members/999/loans").status_code == 404


def test_validation():
    assert client.post("/books", json={"title": "", "author": "x"}).status_code == 422
