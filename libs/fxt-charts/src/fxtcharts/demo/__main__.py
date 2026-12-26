import sys

from .app import build


def main() -> int:
    return build().run()


if __name__ == "__main__":
    sys.exit(main())
