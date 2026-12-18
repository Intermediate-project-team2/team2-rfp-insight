"""Run with python -m src check from the repository root."""

import argparse
import sys
from pathlib import Path

from .config import ConfigurationError, load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RFP Insight 로컬 환경 점검 (외부 API 호출 없음)")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Python 버전과 로컬 설정 확인")
    check.add_argument("--env-file", type=Path, help="선택할 환경변수 파일 경로")
    args = parser.parse_args(argv)

    if sys.version_info[:2] != (3, 12):
        print("FAIL: Python 3.12 가상환경에서 실행하세요.", file=sys.stderr)
        return 1
    try:
        settings = load_settings(args.env_file)
        if not settings.data_dir.is_dir():
            raise ConfigurationError("RFP_DATA_DIR에 해당하는 디렉터리가 없습니다.")
    except (ConfigurationError, OSError, ValueError):
        # Do not print values, paths, or raw exception details from local settings.
        print("FAIL: 로컬 설정을 확인하세요 (환경파일, RFP_DATA_DIR, RFP_LOG_LEVEL, RFP_CONFIG_FILE과 설정 파일).", file=sys.stderr)
        return 1

    print("OK: Python 3.12 / 로컬 설정 / 설정 파일 / 데이터 디렉터리")
    print("외부 API 및 모델 연결: 검증 대상 아님")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
