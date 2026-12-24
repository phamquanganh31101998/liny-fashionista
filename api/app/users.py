"""Quản lý tài khoản từ dòng lệnh: python -m app.users set|remove|list [tên]"""

import argparse
import getpass
import sys

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import Credentials, hasher
from app.clients import get_engine
from app.models import LoginSession, User

MIN_PASSWORD = 10


def set_password(db: Session, username: str, password: str) -> None:
    """Tạo tài khoản, hoặc đổi mật khẩu và đăng xuất mọi thiết bị nếu đã có."""
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Mật khẩu cần ít nhất {MIN_PASSWORD} ký tự")
    # Cùng luật với lúc đăng nhập, để không tạo ra tài khoản mà không đăng nhập được.
    username = Credentials(username=username, password=password).username
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        db.add(User(username=username, password_hash=hasher.hash(password)))
    else:
        user.password_hash = hasher.hash(password)
        db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    db.commit()


def remove(db: Session, username: str) -> bool:
    removed = db.execute(delete(User).where(User.username == username.strip().lower())).rowcount
    db.commit()
    return removed > 0


def read_password() -> str:
    if not sys.stdin.isatty():  # script truyền qua stdin, để mật khẩu không nằm trong tham số lệnh
        return sys.stdin.readline().rstrip("\n")
    password = getpass.getpass("Mật khẩu: ")
    if getpass.getpass("Nhập lại: ") != password:
        raise ValueError("Hai lần nhập không giống nhau")
    return password


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.users")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    for name in ("set", "remove"):
        commands.add_parser(name).add_argument("username")
    args = parser.parse_args()

    with Session(get_engine()) as db:
        if args.command == "list":
            for username in db.scalars(select(User.username).order_by(User.username)):
                print(username)
        elif args.command == "set":
            try:
                set_password(db, args.username, read_password())
            except ValueError as exc:
                sys.exit(f"Lỗi: {exc}")
            print(f"Đã lưu tài khoản {args.username}")
        elif not remove(db, args.username):
            sys.exit(f"Không có tài khoản {args.username}")


if __name__ == "__main__":
    main()
