"""Check, on a throwaway machine, that the CLI can keep, read and delete a session."""

from __future__ import annotations

import time

from davdeploy import cli_auth


def main() -> None:
    if cli_auth.load_session():
        raise SystemExit("This computer is signed in; run this only on a throwaway machine.")
    # As long as a real one: Windows limits how much its password store keeps.
    session = cli_auth.CliSession(cli_auth.DEFAULT_API_URL, "a" * 80, "r" * 80, int(time.time()) + 3600)
    print("kept in:", cli_auth._save_session(session))
    assert cli_auth.load_session() == session
    cli_auth._delete_stored()
    assert cli_auth.load_session() is None
    print("kept, read and deleted")


if __name__ == "__main__":
    main()
