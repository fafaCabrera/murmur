import sys

from app_config import load_config


def main() -> int:
    if len(sys.argv) != 2:
        return 1

    value = load_config()
    for part in sys.argv[1].split("."):
        if not isinstance(value, dict) or part not in value:
            return 1
        value = value[part]

    if isinstance(value, str) and value:
        print(value)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
