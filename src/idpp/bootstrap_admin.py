from __future__ import annotations

from getpass import getpass

from idpp.config import Settings
from idpp.db import build_engine, build_session_factory
from idpp.users import InitialAdministratorAlreadyExists, create_initial_admin


def main() -> None:
    settings = Settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)

    username = input("Initial administrator username: ").strip()
    password = getpass("Initial administrator password: ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")

    try:
        with session_factory.begin() as session:
            admin = create_initial_admin(
                session,
                username=username,
                password=password,
            )
            admin_id = admin.id
    except InitialAdministratorAlreadyExists as error:
        raise SystemExit("An active administrator already exists.") from error

    print(f"Created initial administrator {username!r} ({admin_id}).")
    engine.dispose()


if __name__ == "__main__":
    main()
