동네 도서관 대출 API

- FASTAIP
- 사서는 책을 등록하고, 회원은 책을 빌리고 반납하는 API를 만든다.
- 저장은 메모리(서버를 끄면 사라짐). DB·파일 저장은 하지 않는다.

## 실행

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

브라우저에서 http://127.0.0.1:8000/docs 를 열면 API를 바로 시험해 볼 수 있다.

## 테스트

```bash
pytest -q
```

## 엔드포인트

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | /books | 사서: 책 등록 `{title, author}` |
| GET | /books | 책 목록 (`?available=true` 로 대출 가능한 책만) |
| GET | /books/{id} | 책 조회 |
| POST | /members | 회원 등록 `{name}` |
| GET | /members | 회원 목록 |
| GET | /members/{id}/loans | 회원이 현재 빌린 책 목록 |
| POST | /loans | 대출 `{member_id, book_id}` (이미 대출 중이면 409) |
| POST | /loans/{id}/return | 반납 (이미 반납했으면 409) |
| GET | /loans | 전체 대출 기록 |
