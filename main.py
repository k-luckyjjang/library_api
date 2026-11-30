"""동네 도서관 대출 API (메모리 저장, 서버를 끄면 데이터가 사라짐)."""

from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

app = FastAPI(title="동네 도서관 대출 API")


# ---------- 모델 ----------
class BookCreate(BaseModel):
    title: str = Field(min_length=1)
    author: str = Field(min_length=1)


class Book(BookCreate):
    id: int
    available: bool = True


class MemberCreate(BaseModel):
    name: str = Field(min_length=1)


class Member(MemberCreate):
    id: int


class LoanCreate(BaseModel):
    member_id: int
    book_id: int


class Loan(LoanCreate):
    id: int
    loaned_at: datetime
    returned_at: Optional[datetime] = None


# ---------- 메모리 저장소 ----------
books: dict[int, Book] = {}
members: dict[int, Member] = {}
loans: dict[int, Loan] = {}
_counters = {"book": 0, "member": 0, "loan": 0}


def _next_id(kind: str) -> int:
    _counters[kind] += 1
    return _counters[kind]


def reset_storage() -> None:
    """테스트용: 저장소 초기화."""
    books.clear()
    members.clear()
    loans.clear()
    for k in _counters:
        _counters[k] = 0


def _get_book(book_id: int) -> Book:
    if book_id not in books:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "책을 찾을 수 없습니다.")
    return books[book_id]


def _get_member(member_id: int) -> Member:
    if member_id not in members:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "회원을 찾을 수 없습니다.")
    return members[member_id]


# ---------- 책 (사서) ----------
@app.post("/books", response_model=Book, status_code=status.HTTP_201_CREATED)
def create_book(data: BookCreate):
    book = Book(id=_next_id("book"), **data.model_dump())
    books[book.id] = book
    return book


@app.get("/books", response_model=list[Book])
def list_books(available: Optional[bool] = None):
    result = list(books.values())
    if available is not None:
        result = [b for b in result if b.available == available]
    return result


@app.get("/books/{book_id}", response_model=Book)
def get_book(book_id: int):
    return _get_book(book_id)


# ---------- 회원 ----------
@app.post("/members", response_model=Member, status_code=status.HTTP_201_CREATED)
def create_member(data: MemberCreate):
    member = Member(id=_next_id("member"), **data.model_dump())
    members[member.id] = member
    return member


@app.get("/members", response_model=list[Member])
def list_members():
    return list(members.values())


@app.get("/members/{member_id}/loans", response_model=list[Loan])
def member_loans(member_id: int):
    _get_member(member_id)
    return [l for l in loans.values() if l.member_id == member_id and l.returned_at is None]


# ---------- 대출 / 반납 ----------
@app.post("/loans", response_model=Loan, status_code=status.HTTP_201_CREATED)
def borrow_book(data: LoanCreate):
    _get_member(data.member_id)
    book = _get_book(data.book_id)
    if not book.available:
        raise HTTPException(status.HTTP_409_CONFLICT, "이미 대출 중인 책입니다.")
    loan = Loan(id=_next_id("loan"), loaned_at=datetime.now(), **data.model_dump())
    loans[loan.id] = loan
    book.available = False
    return loan


@app.post("/loans/{loan_id}/return", response_model=Loan)
def return_book(loan_id: int):
    if loan_id not in loans:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "대출 기록을 찾을 수 없습니다.")
    loan = loans[loan_id]
    if loan.returned_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "이미 반납된 대출입니다.")
    loan.returned_at = datetime.now()
    books[loan.book_id].available = True
    return loan


@app.get("/loans", response_model=list[Loan])
def list_loans():
    return list(loans.values())
