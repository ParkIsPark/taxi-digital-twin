"""Run the locked Loop 16 evaluation with a Windows-safe receipt reservation."""
import os
from pathlib import Path
import sys


def main():
    if sys.platform != 'win32':
        print('error: this evaluation wrapper requires Windows', file=sys.stderr)
        return 1

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from module3_prediction import calibrate_loop16 as cal

    def reserve_receipt(path, data):
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_BINARY
        if hasattr(os, 'O_NOFOLLOW'):
            flags |= os.O_NOFOLLOW
        fd = os.open(path, flags, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(cal.json_bytes(data))
            stream.flush()
            os.fsync(stream.fileno())

    cal.reserve_receipt = reserve_receipt
    return cal.main(['evaluate', *sys.argv[1:]])


if __name__ == '__main__':
    sys.exit(main())
