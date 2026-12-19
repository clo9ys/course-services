import argparse
from datetime import timedelta
from uuid import UUID, uuid4

from src.core.config import get_settings
from src.domain.enums import Role
from src.web.security import issue_token


def main() -> None:
    parser = argparse.ArgumentParser(description="Выпустить JWT для разработки")
    parser.add_argument("role", choices=[role.value for role in Role])
    parser.add_argument("--sub", type=UUID, default=None)
    parser.add_argument("--hours", type=int, default=12)
    args = parser.parse_args()
    user_id = args.sub or uuid4()
    token = issue_token(
        user_id,
        Role(args.role),
        get_settings().auth,
        ttl=timedelta(hours=args.hours),
    )
    print(f"sub={user_id}")
    print(token)


if __name__ == "__main__":
    main()
