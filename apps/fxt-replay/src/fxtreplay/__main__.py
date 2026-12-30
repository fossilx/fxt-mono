import sys


def main() -> int:
    from .qt.main import build
    return build().run()


if __name__ == "__main__":
    sys.exit(main())
