import sys


def main() -> int:
    from .qt.app import main as qt_main
    return qt_main()


if __name__ == "__main__":
    sys.exit(main())
